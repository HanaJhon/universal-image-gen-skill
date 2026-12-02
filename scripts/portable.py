"""Portable config file for agents where the user cannot edit skill files.

Some hosted agents give the user no way to edit files inside the skill, no
terminal, and no reachable localhost console. What they *do* give is an upload
box: the user drops a small JSON file into the chat, and the runtime exposes it
somewhere readable (``/mnt/data``, an uploads folder, the working directory).

This module finds and normalises such a file. Two accepted shapes:

Single profile (most convenient to hand-write or export)::

    {
      "api_key": "sk-...",
      "base_url": "https://api.openai.com/v1",
      "protocol": "openai",
      "model": "gpt-image-2.5-sunburst"
    }

Full store, identical to ``profiles.json`` (what ``config export`` writes)::

    {"active_profile": "openai-1", "profiles": {"openai-1": {...}}}

Nothing here is ever printed with a key in it: only paths and names leave the
process.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

FILENAMES = ("imagegen-config.json", "uig-config.json", "universal-image-gen.json")

DEFAULT_BASE = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com",
}

# Upload locations used by common hosted runtimes. Non-existent paths are
# skipped, so listing every vendor's convention costs nothing on a laptop.
UPLOAD_DIRS = (
    "/mnt/data",
    "/mnt/data/uploads",
    "/mnt/user-data/uploads",
    "/mnt/user-data/outputs",
    "/home/oai/share",
    "/content",
    "/tmp/uploads",
)


def search_dirs() -> list[Path]:
    """Directories that are checked for a dropped-in config, in order."""
    dirs: list[Path] = []

    def add(value: str | Path | None) -> None:
        if not value:
            return
        p = Path(str(value)).expanduser()
        if p not in dirs:
            dirs.append(p)

    for entry in (os.environ.get("UIG_CONFIG_DIRS") or "").split(os.pathsep):
        add(entry)
    add(os.environ.get("UIG_UPLOAD_DIR"))
    add(Path.cwd())
    for entry in UPLOAD_DIRS:
        add(entry)
    add(Path.home() / "Downloads")
    add(Path.home() / "Desktop")
    add(Path.home() / "Documents")
    add(Path(__file__).resolve().parent.parent)  # the skill directory itself
    return dirs


def find() -> Path | None:
    """Return the first portable config file found, or None.

    An explicit ``--config-file`` / ``UIG_CONFIG_FILE`` is authoritative: if the
    named file is missing we report nothing instead of silently substituting a
    different file the user did not ask for.
    """
    explicit = (os.environ.get("UIG_CONFIG_FILE") or "").strip()
    if explicit:
        p = Path(explicit).expanduser()
        return p if p.is_file() else None
    for directory in search_dirs():
        try:
            if not directory.is_dir():
                continue
        except OSError:
            continue
        for name in FILENAMES:
            candidate = directory / name
            try:
                if candidate.is_file():
                    return candidate
            except OSError:
                continue
    return None


def _normalise_profile(name: str, item: dict, index: int) -> dict:
    protocol = str(item.get("protocol") or "openai").strip().lower()
    if protocol not in DEFAULT_BASE:
        protocol = "openai"
    key = str(item.get("api_key") or item.get("key") or item.get("token") or "").strip()
    key_env = str(item.get("key_env") or "").strip()
    if key:
        secret = {"kind": "plain", "value": key}
    elif key_env:
        secret = {"kind": "env", "name": key_env}
    else:
        secret = {"kind": "env", "name": "UIG_API_KEY"}
    return {
        "name": name,
        "protocol": protocol,
        "base_url": str(item.get("base_url") or item.get("base")
                        or DEFAULT_BASE[protocol]).strip().rstrip("/"),
        "default_model": str(item.get("default_model") or item.get("model") or "").strip(),
        "models": list(item.get("models") or []),
        "secret": secret,
        "created_at": "",
        "extra": dict(item.get("extra") or {}),
        "source": "portable",
    }


def normalise(data: dict, path: Path) -> dict:
    """Turn any accepted shape into a store dict with profile entries."""
    profiles: dict[str, dict] = {}

    if not isinstance(data, dict):
        raise RuntimeError(f"便携配置文件格式不正确（需要 JSON 对象）：{path}")

    raw = data.get("profiles")
    if isinstance(raw, dict) and raw:
        for index, (name, item) in enumerate(raw.items()):
            if not isinstance(item, dict):
                continue
            profile = _normalise_profile(str(item.get("name") or name), item, index)
            profiles[profile["name"]] = profile
    elif isinstance(raw, list) and raw:
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("profile") or f"portable-{index + 1}")
            profiles[name] = _normalise_profile(name, item, index)
    elif isinstance(data, dict) and any(
            k in data for k in ("api_key", "key", "token", "base_url", "model")):
        # A single flat profile.
        protocol = str(data.get("protocol") or "openai").strip().lower()
        name = str(data.get("name") or data.get("profile")
                   or f"portable-{protocol}")
        profiles[name] = _normalise_profile(name, data, 0)

    if not profiles:
        raise RuntimeError(
            f"便携配置 {path} 里没有可用的接口配置。"
            "至少需要 api_key 与 base_url，或 profiles 对象。")

    active = data.get("active_profile")
    if active not in profiles:
        active = next(iter(profiles))
    return {"version": 1, "active_profile": active, "profiles": profiles}


def load(path: str | Path) -> dict:
    p = Path(path).expanduser()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RuntimeError(f"便携配置读取失败：{p}（{exc}）") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"便携配置不是合法 JSON：{p}（{exc}）") from exc
    return normalise(data, p)


def status() -> dict:
    """Safe-to-print discovery status, for the needs-setup payload."""
    found = find()
    dirs = [str(d) for d in search_dirs()]
    return {
        "found": str(found) if found else None,
        "filenames": list(FILENAMES),
        "searched_dirs": dirs[:12],
    }
