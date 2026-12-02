"""Interactive setup guide. The key is entered with getpass: it is never echoed,
never stored in shell history, and never needs to appear in an agent chat.
"""
from __future__ import annotations

import getpass
import json
import sys

from backend_registry import get_backend
from common import load_config, config_path
from config import DEFAULT_BASE, add_profile, public_view

IMAGE_HINTS = ("image", "imagen", "banana", "flux", "seedream", "gpt-image", "dall")


def _choose(prompt: str, options: list[str], default: int = 0) -> str:
    print(prompt)
    for i, opt in enumerate(options, 1):
        mark = " <- 默认" if i - 1 == default else ""
        print(f"  {i}. {opt}{mark}")
    raw = input(f"请输入序号 [默认 {default + 1}]：").strip()
    if not raw:
        return options[default]
    try:
        idx = int(raw) - 1
        return options[idx]
    except (ValueError, IndexError):
        return raw


def main(argv: list[str] | None = None) -> int:
    if not sys.stdin.isatty():
        print(json.dumps({
            "ok": False,
            "error": "当前不是交互式终端，隐藏输入不可用。请改用本地配置台："
                     "python scripts/config_server.py",
        }, ensure_ascii=False))
        return 2

    print("=" * 60)
    print("生图接口配置向导")
    print("密钥只在当前终端以隐藏方式输入，不会出现在对话记录中。")
    print("=" * 60)

    protocol = "openai" if _choose(
        "选择接口协议：",
        ["openai  (OpenAI 通用网关协议，默认)", "gemini  (Gemini 原生协议)"], 0
    ).startswith("openai") else "gemini"

    default_url = DEFAULT_BASE[protocol]
    base_url = input(f"接口链接（需含版本路径，回车使用默认）：[{default_url}] ").strip() or default_url
    if protocol == "gemini" and base_url == default_url:
        base_url = default_url

    key = getpass.getpass("API 密钥（输入时不显示，回车确认）：").strip()
    if not key:
        print("密钥为空，已取消。")
        return 1

    print("正在拉取模型列表…")
    models: list[str] = []
    try:
        backend = get_backend(protocol)
        profile_probe = {"base_url": base_url, "extra": {}}
        models = backend.list_models(profile_probe, key)
        print(f"拉取到 {len(models)} 个模型。")
    except Exception as exc:
        print(f"模型拉取失败（{exc}）。可稍后在配置中手动填写模型名。")

    preferred = [m for m in models if any(h in m.lower() for h in IMAGE_HINTS)]
    candidates = preferred or models
    suggested = ""
    for want in ("gpt-image-2.6-sunburst", "gpt-image-2.5-sunburst", "gpt-image-2",
                 "gemini-nano-banana-2.1", "gemini-3.1-flash-image",
                 "gemini-2.5-flash-image"):
        if want in candidates:
            suggested = want
            break
    if not suggested and candidates:
        suggested = candidates[0]

    if candidates:
        shown = candidates[:30]
        print("\n可选模型（生图相关优先）：")
        for i, m in enumerate(shown, 1):
            mark = " <- 推荐" if m == suggested else ""
            print(f"  {i}. {m}{mark}")
        raw = input(f"默认模型序号或直接输入模型名 [默认 {suggested or '无'}]：").strip()
        if raw:
            try:
                model = shown[int(raw) - 1]
            except (ValueError, IndexError):
                model = raw
        else:
            model = suggested
    else:
        model = input(f"请输入默认模型名"
                      f"（{ 'gpt-image-2.6-sunburst' if protocol == 'openai' else 'gemini-3.1-flash-image' }）：").strip()

    cfg = load_config()
    prefix = "openai" if protocol == "openai" else "gemini"
    suggested_name = f"{prefix}-{len([p for p in cfg['profiles'].values() if p.get('protocol') == protocol]) + 1}"
    name = input(f"给这份配置起个名字 [默认 {suggested_name}]：").strip() or suggested_name

    set_active = input("设为当前使用的配置？[Y/n]：").strip().lower() not in ("n", "no")
    try:
        profile = add_profile(name, protocol, base_url, key, model, set_active, models)
    except ValueError as exc:
        print(f"保存失败：{exc}")
        return 1

    print("\n配置完成：")
    print(json.dumps({**public_view(profile), "config_path": str(config_path())},
                     ensure_ascii=False, indent=2))
    print("提示：之后在对话里说“切换生图配置”或“改默认模型”即可，无需再次暴露密钥。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n已取消。")
        raise SystemExit(130)
