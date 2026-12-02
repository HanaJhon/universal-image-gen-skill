"""Profile management: add / list / switch / set default model / remove."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from common import (apply_config_file, config_path, empty_config,
                    extract_config_file, load_config, mask_secret, now_iso,
                    profile_key_summary, save_config)
import secret_store

DEFAULT_BASE = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com",
}


def _validate_protocol(protocol: str) -> str:
    protocol = (protocol or "openai").lower()
    if protocol not in ("openai", "gemini"):
        raise ValueError("协议只能是 openai 或 gemini")
    return protocol


def add_profile(name: str, protocol: str, base_url: str, key: str,
                model: str = "", set_active: bool = False,
                models: list[str] | None = None) -> dict:
    cfg = load_config()
    protocol = _validate_protocol(protocol)
    name = (name or "").strip()
    if not name:
        prefix = "openai" if protocol == "openai" else "gemini"
        i = 1
        while f"{prefix}-{i}" in cfg["profiles"]:
            i += 1
        name = f"{prefix}-{i}"
    if name in cfg["profiles"]:
        raise ValueError(f"配置 {name!r} 已存在，换一个名字或先删除")

    ref = secret_store.put_secret(name, key)
    profile = {
        "name": name,
        "protocol": protocol,
        "base_url": (base_url or DEFAULT_BASE[protocol]).strip().rstrip("/"),
        "default_model": model,
        "models": models or [],
        "secret": ref,
        "created_at": now_iso(),
        "extra": {},
    }
    cfg["profiles"][name] = profile
    if set_active or cfg.get("active_profile") is None:
        cfg["active_profile"] = name
    save_config(cfg)
    return profile


def active_profile(cfg: dict | None = None) -> dict:
    cfg = cfg or load_config()
    name = cfg.get("active_profile")
    if not name or name not in cfg["profiles"]:
        if not cfg["profiles"]:
            raise RuntimeError(
                "尚未配置任何接口。请运行配置引导：\n"
                "  python <skill>/scripts/setup_wizard.py\n"
                "或在对话中说“配置生图接口”。"
            )
        name = sorted(cfg["profiles"])[0]
        cfg["active_profile"] = name
        # A read-only portable store must still work: keep the choice in memory.
        save_config(cfg, soft=True)
    return cfg["profiles"][name]


def use_profile(name: str) -> dict:
    cfg = load_config()
    if name not in cfg["profiles"]:
        raise ValueError(f"找不到配置 {name!r}")
    cfg["active_profile"] = name
    save_config(cfg)
    return cfg["profiles"][name]


def set_default_model(name: str, model: str) -> dict:
    cfg = load_config()
    if name not in cfg["profiles"]:
        raise ValueError(f"找不到配置 {name!r}")
    cfg["profiles"][name]["default_model"] = model
    save_config(cfg)
    return cfg["profiles"][name]


def remove_profile(name: str) -> None:
    cfg = load_config()
    if name not in cfg["profiles"]:
        raise ValueError(f"找不到配置 {name!r}")
    secret_store.remove_secret(name, cfg["profiles"][name])
    del cfg["profiles"][name]
    if cfg.get("active_profile") == name:
        cfg["active_profile"] = sorted(cfg["profiles"])[0] if cfg["profiles"] else None
    save_config(cfg)


def public_view(profile: dict) -> dict:
    return {
        "name": profile.get("name"),
        "protocol": profile.get("protocol"),
        "base_url": profile.get("base_url"),
        "default_model": profile.get("default_model"),
        "key": profile_key_summary(profile),
        "models": len(profile.get("models") or []),
        "source": profile.get("source", "file"),
    }


def export_portable(out: str, names: list[str] | None = None,
                    with_key: bool = False) -> dict:
    """Write a self-contained config file meant to be carried between machines.

    With ``--with-key`` the plaintext key lands in the file and *nowhere else*:
    the returned summary never contains it, so exporting from a local agent and
    uploading the file into a hosted chat never puts the key in a transcript.
    """
    from pathlib import Path
    cfg = load_config()
    selected = names or list(cfg["profiles"])
    missing = [n for n in selected if n not in cfg["profiles"]]
    if missing:
        raise ValueError(f"找不到配置：{', '.join(missing)}")
    if not selected:
        raise ValueError("当前没有任何配置可导出，请先完成配置")

    profiles: dict[str, dict] = {}
    keys_included = 0
    for name in selected:
        p = cfg["profiles"][name]
        item = {
            "name": p.get("name") or name,
            "protocol": p.get("protocol"),
            "base_url": p.get("base_url"),
            "default_model": p.get("default_model"),
            "models": p.get("models") or [],
            "extra": p.get("extra") or {},
        }
        if with_key:
            key = secret_store.get_secret(p)
            if key:
                item["api_key"] = key
                keys_included += 1
        profiles[name] = item

    payload = {
        "version": 1,
        "active_profile": cfg.get("active_profile") if cfg.get("active_profile") in profiles
                          else selected[0],
        "profiles": profiles,
    }
    target = Path(out).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    try:
        target.chmod(0o600)
    except OSError:
        pass
    return {
        "ok": True,
        "path": str(target),
        "profiles": list(profiles),
        "contains_keys": keys_included > 0,
        "keys_included": keys_included,
        "usage": f"python <skill>/scripts/imagegen.py config list --config-file {target}",
        "note": "文件里含明文密钥，仅用于上传到你信任的会话；不要提交到代码仓库。"
                if keys_included else "未包含密钥，仍需设置 UIG_API_KEY 环境变量才能出图。",
    }


def import_portable(path: str) -> dict:
    """Merge a portable file into the local store (keys become encrypted)."""
    import portable
    data = portable.load(path)
    cfg = load_config()
    added, renamed = [], []
    for name, item in data["profiles"].items():
        final = name
        if final in cfg["profiles"]:
            i = 2
            while f"{name}-{i}" in cfg["profiles"]:
                i += 1
            final = f"{name}-{i}"
            renamed.append({"from": name, "to": final})
        key = secret_store_ref_key(item)
        profile = {
            "name": final,
            "protocol": item["protocol"],
            "base_url": item["base_url"],
            "default_model": item["default_model"],
            "models": item.get("models") or [],
            "secret": secret_store.put_secret(final, key) if key else item["secret"],
            "created_at": now_iso(),
            "extra": item.get("extra") or {},
        }
        cfg["profiles"][final] = profile
        added.append(final)
    if not cfg.get("active_profile") or cfg["active_profile"] not in cfg["profiles"]:
        cfg["active_profile"] = added[0]
    save_config(cfg)
    return {"ok": True, "imported": added, "renamed": renamed,
            "active_profile": cfg["active_profile"],
            "config_path": str(config_path())}


def secret_store_ref_key(profile: dict) -> str | None:
    ref = profile.get("secret") or {}
    if ref.get("kind") == "plain":
        return ref.get("value")
    if ref.get("kind") == "env":
        return None
    return secret_store.get_secret(profile)


def _cli(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    config_file, argv = extract_config_file(argv)
    apply_config_file(config_file)

    parser = argparse.ArgumentParser(prog="imagegen config")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add", help="新增一个接口配置")
    p_add.add_argument("--name")
    p_add.add_argument("--protocol", choices=["openai", "gemini"], default="openai")
    p_add.add_argument("--base-url", default="")
    p_add.add_argument("--model", default="")
    p_add.add_argument("--key-stdin", action="store_true",
                       help="从标准输入读取密钥（不要通过聊天参数传入密钥）")
    p_add.add_argument("--key-env", help="从指定环境变量读取密钥")
    p_add.add_argument("--set-active", action="store_true")

    sub.add_parser("list", help="列出全部配置")
    p_use = sub.add_parser("use", help="切换当前配置")
    p_use.add_argument("name")
    p_model = sub.add_parser("model", help="设置某个配置的默认模型")
    p_model.add_argument("name")
    p_model.add_argument("model")
    p_show = sub.add_parser("show", help="查看配置（密钥打码）")
    p_show.add_argument("name")
    p_rm = sub.add_parser("remove", help="删除配置")
    p_rm.add_argument("name")
    sub.add_parser("env", help="查看环境变量配置状态（无法运行本机程序的在线 Agent）")

    p_exp = sub.add_parser("export", help="导出可上传的便携配置（在线 Agent 无法编辑文件时用）")
    p_exp.add_argument("--out", default="imagegen-config.json", help="导出路径")
    p_exp.add_argument("--profile", action="append", help="只导出指定配置，可重复")
    p_exp.add_argument("--with-key", action="store_true",
                       help="把密钥写入文件（只写磁盘，不会打印到对话里）")

    p_imp = sub.add_parser("import", help="导入便携配置（密钥会重新加密存储）")
    p_imp.add_argument("file")

    p_share = sub.add_parser("share", help="生成一行配置码，发给在线 Agent 即可完成配置")
    p_share.add_argument("--profile", action="append", help="要分享的配置，可重复")
    p_share.add_argument("--all", action="store_true", help="分享全部配置")
    p_share.add_argument("--out", help="写入文件而不是打印（更隐蔽）")
    p_share.add_argument("--print", dest="force_print", action="store_true",
                         help="即使输出不是终端也打印配置码（会出现在 Agent 窗口里）")

    p_paste = sub.add_parser("paste", help="从标准输入粘贴一行配置完成设置（无需上传文件）")
    p_paste.add_argument("--name", help="配置名，默认沿用同名/新建 chat-N")
    p_paste.add_argument("--model", help="覆盖默认模型")
    p_paste.add_argument("--protocol", choices=["openai", "gemini"])
    p_paste.add_argument("--target", help="写入指定配置文件（默认自动选可写位置）")

    args = parser.parse_args(argv)

    if args.cmd == "add":
        if args.key_stdin:
            key = sys.stdin.readline().rstrip("\r\n")
        elif args.key_env:
            import os
            key = os.environ.get(args.key_env, "")
        else:
            raise SystemExit("为安全起见，密钥请通过 --key-stdin 或 --key-env 提供；"
                             "交互式配置请使用 setup 向导或本地配置台。")
        p = add_profile(args.name, args.protocol, args.base_url, key,
                        args.model, args.set_active)
        print(json.dumps({"ok": True, "profile": public_view(p)}, ensure_ascii=False))
    elif args.cmd == "list":
        cfg = load_config()
        store = cfg.get("_store_path") or str(config_path())
        sources = {p.get("source") for p in cfg["profiles"].values()}
        print(json.dumps({
            "ok": True,
            "config_path": store,
            "config_source": "portable" if "portable" in sources else "file",
            "active_profile": cfg.get("active_profile"),
            "profiles": [public_view(p) for p in cfg["profiles"].values()],
        }, ensure_ascii=False, indent=2))
        if not cfg["profiles"] and not Path(store).exists():
            print(json.dumps({"warning": f"配置文件不存在：{store}"}, ensure_ascii=False))
    elif args.cmd == "use":
        p = use_profile(args.name)
        print(json.dumps({"ok": True, "active_profile": p["name"]}, ensure_ascii=False))
    elif args.cmd == "model":
        p = set_default_model(args.name, args.model)
        print(json.dumps({"ok": True, "profile": public_view(p)}, ensure_ascii=False))
    elif args.cmd == "show":
        cfg = load_config()
        if args.name not in cfg["profiles"]:
            raise SystemExit(f"找不到配置 {args.name!r}")
        p = cfg["profiles"][args.name]
        view = public_view(p)
        view["models"] = p.get("models") or []
        view["extra"] = p.get("extra") or {}
        print(json.dumps(view, ensure_ascii=False, indent=2))
    elif args.cmd == "remove":
        remove_profile(args.name)
        print(json.dumps({"ok": True, "removed": args.name}, ensure_ascii=False))
    elif args.cmd == "env":
        import env_profile
        import platform_env
        import portable
        print(json.dumps({"ok": True, **env_profile.describe(),
                          "platform_env": platform_env.describe(),
                          "portable_file": portable.status()},
                         ensure_ascii=False, indent=2))
    elif args.cmd == "export":
        print(json.dumps(export_portable(args.out, args.profile, args.with_key),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "import":
        print(json.dumps(import_portable(args.file), ensure_ascii=False, indent=2))
    elif args.cmd == "share":
        import quickconfig
        result = quickconfig.share(args.profile, args.all)
        code = result.pop("code")
        # Printing the code into an agent window leaks the key. Only do it on a
        # real terminal, or when the user explicitly asks for it.
        if args.force_print or (not args.out and sys.stdout.isatty()):
            payload = {"ok": True, "code": code, **result}
        else:
            target = Path(args.out).expanduser().resolve() if args.out \
                else (Path.cwd() / "imagegen-share.txt")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code, encoding="utf-8")
            try:
                target.chmod(0o600)
            except OSError:
                pass
            payload = {
                "ok": True,
                "out": str(target),
                "profiles": result["profiles"],
                "contains_keys": result["contains_keys"],
                "next": "配置码已写入上面的文件：请你在本机打开这个文件，复制里面的整行内容，"
                        "作为消息发到在线 Agent 会话里，再让 Agent 执行 config paste。"
                        "（默认不打印是为了避免密钥出现在 Agent 窗口）",
            }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif args.cmd == "paste":
        import quickconfig
        text = sys.stdin.read()
        print(json.dumps(quickconfig.ingest(
            text, name=args.name, model=args.model,
            protocol=args.protocol, target=args.target),
            ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(_cli())
    except (ValueError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
