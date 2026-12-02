"""Profile management: add / list / switch / set default model / remove."""
from __future__ import annotations

import argparse
import json
import sys

from common import (config_path, empty_config, load_config, mask_secret,
                    now_iso, profile_key_summary, save_config)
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
        save_config(cfg)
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
    }


def _cli(argv: list[str] | None = None) -> int:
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
        print(json.dumps({
            "ok": True,
            "config_path": str(config_path()),
            "active_profile": cfg.get("active_profile"),
            "profiles": [public_view(p) for p in cfg["profiles"].values()],
        }, ensure_ascii=False, indent=2))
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
        print(json.dumps({"ok": True, **env_profile.describe()},
                         ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(_cli())
    except (ValueError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
