#!/usr/bin/env python3
"""Unified entry point for the universal-image-gen skill.

Examples:
  python imagegen.py generate --prompt "一只在雨夜窗台上的橘猫" --out ./out
  python imagegen.py generate --prompt "把背景换成海边" --image ./source.png --mask ./mask.png
  python imagegen.py generate --prompt "..." --protocol gemini --aspect 1:1
  python imagegen.py expand --image ./source.png --aspect 16:9 --prompt "向四周扩展场景"
  python imagegen.py config list
  python imagegen.py setup
  python imagegen.py serve-config
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

# Allow running from any cwd via absolute path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend_registry import get_backend, effective_protocol
from common import (apply_config_file, config_path, detect_mime,
                    ext_for_mime, extract_config_file, load_config, sha256,
                    config_path as _config_path)
from config import active_profile, public_view
import presets
import secret_store
import config as config_mod
import env_profile as env_profile_mod
import platform_env as platform_env_mod
import portable as portable_mod
import setup_wizard
import config_server
import outpaint


def _need_setup() -> dict:
    return {
        "ok": False,
        "needs_setup": True,
        "error": "尚未配置生图接口。按运行环境选最省事的一种：\n"
                 "  A. 平台已注入 OPENAI_API_KEY / GEMINI_API_KEY：什么都不用做，"
                 "直接 generate（报告里 profile_source=platform-env）\n"
                 "  B. 在线 Agent 没有变量设置、也不想传文件：让用户发一行 "
                 "`接口地址 | 密钥 | 模型`，执行 "
                 "`printf '%s' '<那行内容>' | python <skill>/scripts/imagegen.py config paste`\n"
                 "     （本地已配置好时更省事：终端跑 config share，把输出的一行码发过来再 paste）\n"
                 "  C. 平台能设密钥/环境变量：UIG_API_KEY / UIG_BASE_URL / UIG_PROTOCOL / UIG_MODEL\n"
                 "  D. 能上传附件：上传 imagegen-config.json，命令加 --config-file <路径>\n"
                 "  E. 本机：python scripts/imagegen.py serve-config 或 setup_wizard.py",
        "env_fallback": {
            "variables": ["UIG_API_KEY", "UIG_BASE_URL", "UIG_PROTOCOL", "UIG_MODEL"],
            "current": env_profile_mod.describe(),
        },
        "platform_env": platform_env_mod.describe(),
        "portable_file": portable_mod.status(),
        "config_path": str(config_path()),
        "paste_example": "https://api.example.com/v1 | sk-xxxx | nano-banana-pro",
    }


def _pick_profile(cfg: dict, args: argparse.Namespace) -> dict | None:
    """Resolve the profile to use, including env fallbacks.

    Saved profiles always win. Then an explicitly requested `--profile env`,
    then platform-injected credentials (zero-config), then the UIG_* variables.
    """
    name = getattr(args, "profile", None)
    env_p = env_profile_mod.from_env()
    platform_p = platform_env_mod.from_env()
    if name == "env":
        return env_p or platform_p
    if name == "platform":
        return platform_p
    if cfg["profiles"]:
        return _resolve_profile(cfg, name, getattr(args, "protocol", None))
    if name:
        return None  # a specific named profile was requested but none is saved
    return platform_p or env_p


def _resolve_profile(cfg: dict, profile_name: str | None, protocol: str | None) -> dict:
    if profile_name:
        if profile_name not in cfg["profiles"]:
            raise RuntimeError(f"找不到配置 {profile_name!r}，用 config list 查看可用配置")
        return cfg["profiles"][profile_name]
    if protocol:
        matches = [p for p in cfg["profiles"].values() if p.get("protocol") == protocol]
        if not matches:
            raise RuntimeError(f"没有协议为 {protocol} 的配置，请先添加")
        active = cfg["profiles"].get(cfg.get("active_profile"))
        if active and active.get("protocol") == protocol:
            return active
        return matches[0]
    return active_profile(cfg)


def _save_bytes(raw: bytes, out_dir: Path, stem: str, index: int, total: int) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    name = stem if total == 1 else f"{stem}-{index + 1}"
    mime = detect_mime(raw)
    candidate = out_dir / f"{name}{ext_for_mime(mime)}"
    n = 1
    while candidate.exists():
        candidate = out_dir / f"{name}-{n}{ext_for_mime(mime)}"
        n += 1
    # Write the upstream bytes exactly as received: no re-encode, no resize.
    candidate.write_bytes(raw)
    return candidate


def cmd_generate(args: argparse.Namespace) -> int:
    cfg = load_config()
    profile = _pick_profile(cfg, args)
    if profile is None:
        print(json.dumps(_need_setup(), ensure_ascii=False))
        return 2

    protocol = profile.get("protocol", "openai")
    if args.model:
        profile = dict(profile)
        profile["default_model"] = args.model

    key = secret_store.get_secret(profile)
    if not key:
        print(json.dumps({
            "ok": False, "needs_setup": True,
            "error": f"配置 {profile['name']!r} 的密钥不可用（可能已更换用户或系统）。"
                     "请重新运行配置引导。",
        }, ensure_ascii=False))
        return 2

    # Some gateways (grsai) silently ignore size on nano-banana models via the
    # OpenAI-compatible endpoint. Route those to the native task protocol while
    # keeping the user's saved profile untouched.
    effective = effective_protocol(profile)
    backend = get_backend(effective)
    prompt = args.prompt or ""
    images: list[bytes] = []
    mask: bytes | None = None
    mode = "generate"

    for image_arg in args.image or []:
        p = Path(image_arg).expanduser().resolve()
        if not p.exists():
            raise RuntimeError(f"输入图片不存在：{p}")
        images.append(p.read_bytes())

    if args.mask:
        mp = Path(args.mask).expanduser().resolve()
        if not mp.exists():
            raise RuntimeError(f"蒙版文件不存在：{mp}")
        mask = mp.read_bytes()
        if not images:
            raise RuntimeError("使用蒙版时必须提供 --image")

    if not prompt:
        raise RuntimeError("缺少提示词：请用 --prompt 提供")

    model = profile.get("default_model") or ""
    layout = presets.resolve_layout(
        effective, model, size=args.size, aspect=args.aspect,
        reference_images=images,
    )
    size = layout["size"]
    aspect = layout["aspect"]

    started = time.time()
    if images or mask is not None:
        results = backend.edit(profile, key, prompt=prompt, images=images, mask=mask,
                               size=size, quality=args.quality, aspect=aspect,
                               n=args.n, output_format=args.format, timeout=args.timeout)
        mode = "inpaint" if mask is not None else "image-to-image"
    else:
        results = backend.generate(profile, key, prompt=prompt, size=size,
                                   quality=args.quality, aspect=aspect,
                                   n=args.n, output_format=args.format,
                                   timeout=args.timeout)

    return _emit_result(
        results=results, out=args.out, filename=args.filename, prompt=prompt,
        started=started, extra={
            "mode": mode,
            "profile": profile["name"],
            "profile_source": profile.get("source", "file"),
            "protocol": effective,
            "configured_protocol": protocol,
            "routed": effective != protocol,
            "model": profile.get("default_model"),
            "layout": layout,
        },
    )


def _emit_result(*, results: list, out: str | None, filename: str, prompt: str,
                 started: float, extra: dict) -> int:
    """Save upstream bytes verbatim and print one JSON report line."""
    out_dir = Path(out).expanduser().resolve() if out else Path.cwd() / "imagegen-output"
    saved = [_save_bytes(r.data, out_dir, filename, i, len(results))
             for i, r in enumerate(results)]

    preview_lines = ["# 生图结果", ""]
    for p in saved:
        preview_lines.append(f"![生成图片]({p.name})")
        preview_lines.append("")
        preview_lines.append(f"- 原图：`{p}`")
    if prompt:
        preview_lines.append(f"- 提示词：{prompt}")
    preview_path = out_dir / "preview.md"
    preview_path.write_text("\n".join(preview_lines) + "\n", encoding="utf-8")

    report = {
        "ok": True,
        **extra,
        "prompt": prompt,
        "elapsed_seconds": round(time.time() - started, 2),
        "original_bytes_preserved": True,
        "images": [{
            "path": str(p),
            "mime": detect_mime(p.read_bytes()),
            "bytes": p.stat().st_size,
            "sha256": sha256(p.read_bytes()),
        } for p in saved],
        "preview_md": str(preview_path),
    }
    print(json.dumps(report, ensure_ascii=False))
    return 0


def cmd_expand(args: argparse.Namespace) -> int:
    """Expand an image onto an official-size canvas (outpaint)."""
    cfg = load_config()
    profile = _pick_profile(cfg, args)
    if profile is None:
        print(json.dumps(_need_setup(), ensure_ascii=False))
        return 2

    configured = profile.get("protocol", "openai")
    if args.model:
        profile = dict(profile)
        profile["default_model"] = args.model

    key = secret_store.get_secret(profile)
    if not key:
        print(json.dumps({
            "ok": False, "needs_setup": True,
            "error": f"配置 {profile['name']!r} 的密钥不可用，请重新运行配置引导。",
        }, ensure_ascii=False))
        return 2

    if not args.image:
        raise RuntimeError("扩图需要 --image 指定原图")
    source_path = Path(args.image).expanduser().resolve()
    if not source_path.is_file():
        raise RuntimeError(f"输入图片不存在：{source_path}")
    source = source_path.read_bytes()

    effective = effective_protocol(profile)
    backend = get_backend(effective)
    model = profile.get("default_model") or ""

    ratio, ratio_notes = presets.target_ratio(
        model, aspect=args.aspect, source_size=_image_dims(source))
    layout = presets.resolve_layout(
        effective, model, size=args.size or None, aspect=ratio,
        reference_images=[source],
    )
    tier = layout["resolution"]
    prepared = outpaint.build_canvas(
        source, model, ratio=ratio, tier=tier,
        pad=outpaint.parse_pad(args.pad), protocol=effective,
    )
    meta = prepared["meta"]
    meta["notes"] = ratio_notes + [
        "原图超过官方画布，已等比缩小后再扩图" if meta["downscaled"]
        else "原图未超过官方画布，按原尺寸置中后扩图",
    ]
    meta["target_size"] = layout["size"]
    meta["official_size_source"] = "model preset"

    started = time.time()
    results = backend.edit(
        profile, key, prompt=args.prompt or "向四周自然扩展画面，保持原有内容",
        images=[prepared["canvas"]], mask=prepared["mask"],
        size=layout["size"], quality=args.quality, aspect=ratio,
        n=args.n, output_format=args.format, timeout=args.timeout,
    )
    return _emit_result(
        results=results, out=args.out, filename=args.filename,
        prompt=args.prompt or "向四周自然扩展画面，保持原有内容",
        started=started, extra={
            "mode": "outpaint",
            "profile": profile["name"],
            "profile_source": profile.get("source", "file"),
            "protocol": effective,
            "configured_protocol": configured,
            "routed": effective != configured,
            "model": model,
            "layout": layout,
            "outpaint": meta,
        },
    )


def _image_dims(raw: bytes) -> tuple[int, int] | None:
    from common import image_dimensions
    return image_dimensions(raw)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="imagegen", description="通用生图技能（OpenAI 网关 / Gemini 原生）",
        epilog="通用选项：--config-file PATH 指定配置文件（只读/沙箱环境的在线 Agent 用它"
               "读取用户上传的 imagegen-config.json），可放在任意子命令之后。",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="生成或编辑图片")
    g.add_argument("--prompt", "-p", default="")
    g.add_argument("--image", action="append", help="参考图/待编辑图，可重复")
    g.add_argument("--mask", help="局部重绘蒙版 PNG（透明/白色为需重绘区域）")
    g.add_argument("--profile", help="指定配置名")
    g.add_argument("--protocol", choices=["openai", "gemini"], help="只指定协议时自动选择对应配置")
    g.add_argument("--model", help="本次临时使用的模型")
    g.add_argument("--size", default=None,
                   help="显式尺寸：1024x1024 / 4K / auto；留空则按模型官方数据自动匹配")
    g.add_argument("--aspect", help="Gemini 宽高比，如 1:1 / 16:9")
    g.add_argument("--quality", help="low / medium / high / xhigh / max")
    g.add_argument("--n", type=int, default=1)
    g.add_argument("--format", default="png", choices=["png", "webp", "jpeg"])
    g.add_argument("--out", help="输出目录")
    g.add_argument("--filename", default="image")
    g.add_argument("--timeout", type=int, default=180)

    e = sub.add_parser("expand", help="扩图：按模型官方尺寸出图，原图过大时先等比缩小")
    e.add_argument("--image", required=True, help="待扩图原图")
    e.add_argument("--prompt", "-p", default="向四周自然扩展画面，保持原有内容")
    e.add_argument("--aspect", help="目标比例，如 16:9；留空则取原图最近官方比例")
    e.add_argument("--size", help="档位 1K/2K/4K，留空默认 4K")
    e.add_argument("--pad", default="0.15",
                   help="每边扩图边距占画布比例 0~0.5（或 15%%），默认 0.15")
    e.add_argument("--profile", help="指定配置名")
    e.add_argument("--protocol", choices=["openai", "gemini"], help="只指定协议时自动选择对应配置")
    e.add_argument("--model", help="本次临时使用的模型")
    e.add_argument("--quality", help="low / medium / high / xhigh / max")
    e.add_argument("--n", type=int, default=1)
    e.add_argument("--format", default="png", choices=["png", "webp", "jpeg"])
    e.add_argument("--out", help="输出目录")
    e.add_argument("--filename", default="expanded")
    e.add_argument("--timeout", type=int, default=180)

    sub.add_parser("setup", help="交互式配置引导（密钥隐藏输入）")
    s = sub.add_parser("serve-config", help="启动本机浏览器配置台")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true")
    s.add_argument("--idle-timeout", type=int, default=900,
                   help="无操作自动退出秒数，0 表示不自动退出")
    s.add_argument("--exit-after-save", type=int, default=0,
                   help="保存成功后 N 秒自动退出，0 表示不自动退出")

    # config subcommands use their own parser
    sub.add_parser("config", help="配置管理（后面接 list/use/model/remove…）")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # --config-file works for every subcommand, including `config` and
    # `serve-config`, so it is pulled out before argparse/dispatch.
    config_file, argv = extract_config_file(argv)
    apply_config_file(config_file)

    if argv and argv[0] == "config":
        return config_mod._cli(argv[1:])
    if argv and argv[0] == "setup":
        return setup_wizard.main(argv[1:])
    if argv and argv[0] == "serve-config":
        return config_server.main(argv[1:])

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd == "generate":
        return cmd_generate(args)
    if args.cmd == "expand":
        return cmd_expand(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
