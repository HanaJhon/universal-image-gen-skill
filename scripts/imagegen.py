#!/usr/bin/env python3
"""Unified entry point for the universal-image-gen skill.

Examples:
  python imagegen.py generate --prompt "一只在雨夜窗台上的橘猫" --out ./out
  python imagegen.py generate --prompt "..." --protocol gemini --aspect 1:1
  python imagegen.py generate --request-file ./edit-request.uig-request.json
  python imagegen.py config list
  python imagegen.py setup
  python imagegen.py serve-config
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import time
from pathlib import Path

# Allow running from any cwd via absolute path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from backends import get_backend
from common import (config_path, detect_mime, ext_for_mime, load_config,
                    sha256, config_path as _config_path)
from config import active_profile, public_view
import secret_store
import studio as studio_mod
import config as config_mod
import setup_wizard
import config_server


def _need_setup() -> dict:
    return {
        "ok": False,
        "needs_setup": True,
        "error": "尚未配置生图接口。请运行配置引导（对话中说“配置生图接口”），"
                 "或执行：python scripts/setup_wizard.py",
        "config_path": str(config_path()),
    }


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


def _decode_data_uri(uri: str) -> bytes:
    if "," not in uri:
        raise RuntimeError("编辑请求中的图片字段不是合法 data URI")
    return base64.b64decode(uri.split(",", 1)[1])


def _load_request(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"读取编辑请求失败：{exc}") from exc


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
    if not cfg["profiles"]:
        print(json.dumps(_need_setup(), ensure_ascii=False))
        return 2

    profile = _resolve_profile(cfg, args.profile, args.protocol)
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

    backend = get_backend(protocol)
    prompt = args.prompt or ""
    images: list[bytes] = []
    mask: bytes | None = None
    mode = "generate"

    if args.request_file:
        req = _load_request(Path(args.request_file).expanduser().resolve())
        prompt = prompt or req.get("prompt", "")
        mode = req.get("mode", "generate")
        if mode == "crop" and req.get("crop", {}).get("data"):
            images = [_decode_data_uri(req["crop"]["data"])]
        elif mode == "outpaint" and req.get("outpaint", {}).get("data"):
            images = [_decode_data_uri(req["outpaint"]["data"])]
            mask_field = "mask_gemini" if protocol == "gemini" else "mask_openai"
            if req.get(mask_field, {}).get("data"):
                mask = _decode_data_uri(req[mask_field]["data"])
        elif mode == "inpaint":
            src = Path(req.get("source", "") or "")
            if str(src) != "." and src.is_file():
                images = [src.read_bytes()]
            mask_field = "mask_gemini" if protocol == "gemini" else "mask_openai"
            if req.get(mask_field, {}).get("data"):
                mask = _decode_data_uri(req[mask_field]["data"])
            if not mask:
                raise RuntimeError("编辑请求中没有蒙版数据")
        else:
            src = Path(req.get("source", "") or "")
            if str(src) != "." and src.is_file():
                images = [src.read_bytes()]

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
            raise RuntimeError("使用蒙版时必须提供 --image 或 --request-file")

    if not prompt:
        raise RuntimeError("缺少提示词：请用 --prompt 提供，或在编辑请求中填写")

    started = time.time()
    if images or mask is not None:
        results = backend.edit(profile, key, prompt=prompt, images=images, mask=mask,
                               size=args.size, quality=args.quality, aspect=args.aspect,
                               n=args.n, output_format=args.format, timeout=args.timeout)
        mode = "inpaint" if mask is not None else "image-to-image"
    else:
        results = backend.generate(profile, key, prompt=prompt, size=args.size,
                                   quality=args.quality, aspect=args.aspect,
                                   n=args.n, output_format=args.format,
                                   timeout=args.timeout)

    out_dir = Path(args.out).expanduser().resolve() if args.out else Path.cwd() / "imagegen-output"
    saved = [_save_bytes(r.data, out_dir, args.filename, i, len(results))
             for i, r in enumerate(results)]

    studio_path = studio_mod.build_studio(
        saved[0], out_dir / "studio.html",
        profile=profile["name"], protocol=protocol,
        model=profile.get("default_model", ""), prompt=prompt,
        sha=sha256(saved[0].read_bytes()),
    )
    studio_mod.build_preview_md(saved[0], out_dir / "preview.md",
                                studio_path=studio_path, prompt=prompt)

    report = {
        "ok": True,
        "mode": mode,
        "profile": profile["name"],
        "protocol": protocol,
        "model": profile.get("default_model"),
        "prompt": prompt,
        "elapsed_seconds": round(time.time() - started, 2),
        "original_bytes_preserved": True,
        "images": [{
            "path": str(p),
            "mime": detect_mime(p.read_bytes()),
            "bytes": p.stat().st_size,
            "sha256": sha256(p.read_bytes()),
        } for p in saved],
        "studio": str(studio_path),
        "preview_md": str(out_dir / "preview.md"),
    }
    print(json.dumps(report, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="imagegen", description="通用生图技能（OpenAI 网关 / Gemini 原生）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="生成或编辑图片")
    g.add_argument("--prompt", "-p", default="")
    g.add_argument("--image", action="append", help="参考图/待编辑图，可重复")
    g.add_argument("--mask", help="局部重绘蒙版 PNG（透明/白色为需重绘区域）")
    g.add_argument("--request-file", help="工作台导出的编辑请求 JSON")
    g.add_argument("--profile", help="指定配置名")
    g.add_argument("--protocol", choices=["openai", "gemini"], help="只指定协议时自动选择对应配置")
    g.add_argument("--model", help="本次临时使用的模型")
    g.add_argument("--size", default="auto", help="如 1024x1024 / auto")
    g.add_argument("--aspect", help="Gemini 宽高比，如 1:1 / 16:9")
    g.add_argument("--quality", help="low / medium / high / xhigh / max")
    g.add_argument("--n", type=int, default=1)
    g.add_argument("--format", default="png", choices=["png", "webp", "jpeg"])
    g.add_argument("--out", help="输出目录")
    g.add_argument("--filename", default="image")
    g.add_argument("--timeout", type=int, default=180)

    sub.add_parser("setup", help="交互式配置引导（密钥隐藏输入）")
    s = sub.add_parser("serve-config", help="启动本机浏览器配置台")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true")

    st = sub.add_parser("studio", help="为已有图片重建预览编辑台")
    st.add_argument("image")
    st.add_argument("--out", default="studio.html")
    st.add_argument("--prompt", default="")

    # config subcommands use their own parser
    sub.add_parser("config", help="配置管理（后面接 list/use/model/remove…）")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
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
    if args.cmd == "studio":
        p = Path(args.image).expanduser().resolve()
        studio_mod.build_studio(p, Path(args.out), profile="-", protocol="-",
                                model="-", prompt=args.prompt, sha=sha256(p.read_bytes()))
        print(json.dumps({"ok": True, "studio": str(Path(args.out))}, ensure_ascii=False))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
