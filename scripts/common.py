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


def config_path() -> Path:
    """Resolve the profile store. Override with UNIVERSAL_IMAGE_GEN_CONFIG."""
    env = os.environ.get("UNIVERSAL_IMAGE_GEN_CONFIG")
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "universal-image-gen" / "profiles.json"


def empty_config() -> dict:
    return {"version": CONFIG_VERSION, "active_profile": None, "profiles": {}}


def load_config() -> dict:
    path = config_path()
    if not path.exists():
        return empty_config()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"配置文件读取失败：{path} ({exc})") from exc
    data.setdefault("version", CONFIG_VERSION)
    data.setdefault("profiles", {})
    data.setdefault("active_profile", None)
    return data


def save_config(cfg: dict) -> Path:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass  # Windows ignores POSIX mode; keys are DPAPI-encrypted there.
    return path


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
