"""Shared helpers for the universal-image-gen skill.

Kept dependency-free on purpose: the skill must run in any agent environment
with just a stock Python 3.10+ installation.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
from datetime import datetime, timezone
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CONFIG_VERSION = 1
# Where the store currently loaded from actually lives. Kept in memory only, so
# a read-only portable file keeps being read from its real path instead of
# being silently "adopted" into the default location.
STORE_KEY = "_store_path"


def config_path() -> Path:
    """Resolve the profile store. Override with UNIVERSAL_IMAGE_GEN_CONFIG."""
    env = os.environ.get("UNIVERSAL_IMAGE_GEN_CONFIG") or os.environ.get("UIG_CONFIG_FILE")
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "universal-image-gen" / "profiles.json"


def empty_config() -> dict:
    return {"version": CONFIG_VERSION, "active_profile": None, "profiles": {}}


def load_config() -> dict:
    path = config_path()
    source = "file"
    if not path.exists():
        # Hosted agents: the user cannot edit skill files or the home directory,
        # but can drop a config file into the chat. Accept it as the store.
        try:
            import portable
            found = portable.find()
        except ImportError:  # pragma: no cover - portable.py ships with the skill
            found = None
        if found is not None:
            path, source = found, "portable"
    if not path.exists():
        return empty_config()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"配置文件读取失败：{path} ({exc})") from exc
    if not isinstance(data.get("profiles"), dict):
        # Hand-written / uploaded file: a single flat profile or a list.
        source = "portable"
        import portable as _portable
        data = _portable.normalise(data, path)
    data.setdefault("version", CONFIG_VERSION)
    data.setdefault("profiles", {})
    data.setdefault("active_profile", None)
    for profile in data["profiles"].values():
        profile.setdefault("source", source)
    data[STORE_KEY] = str(path)
    return data


def save_config(cfg: dict, soft: bool = False) -> Path | None:
    """Persist the store back to wherever it was read from.

    ``soft`` turns an unwritable location (read-only upload mount, sandboxed
    home) into a no-op instead of an error, for code paths that only update
    ``active_profile`` and can safely work in memory.
    """
    target = cfg.get(STORE_KEY)
    path = Path(target) if target else config_path()
    payload = {k: v for k, v in cfg.items() if k != STORE_KEY}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass  # Windows ignores POSIX mode; keys are DPAPI-encrypted there.
        return path
    except OSError as exc:
        if soft:
            return None
        raise RuntimeError(
            f"配置写入失败：{path}（{exc}）。当前环境可能是只读的。\n"
            "可改用：\n"
            "  1. 把便携配置放到可写目录并指定：--config-file /writable/imagegen-config.json\n"
            "  2. 只用环境变量 UIG_API_KEY / UIG_BASE_URL / UIG_PROTOCOL / UIG_MODEL（不落盘）\n"
            "  3. 只读地使用已有配置：generate --profile <名字>，不要执行 config use/model") \
            from exc


def extract_config_file(argv: list[str]) -> tuple[str | None, list[str]]:
    """Pull `--config-file PATH` out of argv before argparse sees it.

    Accepted by every subcommand (generate / expand / config / serve-config),
    which is how a read-only or sandboxed agent points the skill at a config
    file the user dropped into the chat.
    """
    rest: list[str] = []
    path: str | None = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--config-file":
            if i + 1 >= len(argv):
                raise ValueError("--config-file 缺少路径参数")
            path = argv[i + 1]
            i += 2
            continue
        if arg.startswith("--config-file="):
            path = arg.split("=", 1)[1]
            i += 1
            continue
        rest.append(arg)
        i += 1
    return path, rest


def apply_config_file(path: str | None) -> Path | None:
    """Point the process at an explicit store file, writable or not."""
    if not path:
        return None
    resolved = Path(path).expanduser().resolve()
    os.environ["UNIVERSAL_IMAGE_GEN_CONFIG"] = str(resolved)
    # Also recorded as the explicit portable path so auto-discovery cannot
    # substitute a different file when this one is missing.
    os.environ["UIG_CONFIG_FILE"] = str(resolved)
    return resolved


def mask_secret(value: str | None) -> str:
    """Display form of a secret. Never returns enough characters to reuse it."""
    if not value:
        return "(未设置)"
    v = str(value)
    if len(v) <= 8:
        return "*" * len(v)
    return f"{v[:3]}{'*' * min(12, len(v) - 6)}{v[-3:]}"


def profile_key_summary(profile: dict) -> str:
    ref = profile.get("secret") or {}
    if ref.get("kind") == "env":
        return f"环境变量 {ref.get('name', 'UIG_API_KEY')}（未落盘）"
    if ref.get("kind") in ("dpapi-v1", "keyring"):
        return f"{ref.get('kind')}://{ref.get('account', profile.get('name', ''))} (已加密存储)"
    if ref.get("kind") == "plain" or profile.get("api_key"):
        return "明文文件存储（建议重新配置以启用加密）"
    return "(未设置)"


def detect_mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    return "application/octet-stream"


def image_dimensions(data: bytes) -> tuple[int, int] | None:
    """Read pixel dimensions from common image headers, without third-party libs."""
    try:
        if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
            return struct.unpack(">II", data[16:24])
        if data.startswith(b"\xff\xd8\xff"):
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                while i < len(data) and data[i] == 0xFF:
                    i += 1
                if i >= len(data):
                    break
                marker = data[i]
                i += 1
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    continue
                if i + 2 > len(data):
                    break
                length = struct.unpack(">H", data[i:i + 2])[0]
                if length < 2:
                    break
                if (0xC0 <= marker <= 0xCF) and marker not in (0xC4, 0xC8, 0xCC):
                    if i + 7 <= len(data):
                        h, w = struct.unpack(">HH", data[i + 3:i + 7])
                        if w and h:
                            return w, h
                i += length
        if data.startswith((b"GIF87a", b"GIF89a")) and len(data) >= 10:
            return struct.unpack("<HH", data[6:10])
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
            chunk = data[12:16]
            if chunk == b"VP8X":
                w = int.from_bytes(data[24:27], "little") + 1
                h = int.from_bytes(data[27:30], "little") + 1
                return w, h
            if chunk == b"VP8 " and len(data) >= 30:
                w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
                h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
                return w, h
    except (struct.error, IndexError, ValueError):
        return None
    return None


def ext_for_mime(mime: str) -> str:
    return {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }.get(mime, ".bin")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def b64decode_strict(value: str) -> bytes:
    return base64.b64decode(value, validate=False)
