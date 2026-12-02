"""Key storage that keeps API keys out of chat transcripts and out of plaintext.

Priority:
  1. Windows: DPAPI (CryptProtectData) with per-skill entropy -- no extra deps.
  2. Other platforms: OS keyring via the optional `keyring` package.
  3. Last resort: plaintext in the config file with 0600 permissions.

The whole point of this module is that the agent never needs to see the key:
the user types it into a hidden prompt or a localhost page, and only a
reference/encrypted blob lands in the profile store.
"""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import os
import sys

SERVICE = "universal-image-gen"
ENTROPY = b"universal-image-gen/v1"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _make_blob(data: bytes):
    buf = ctypes.create_string_buffer(data if data else b"\x00")
    blob = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    return blob, buf


def _dpapi_transform(plain: bytes, encrypt: bool) -> bytes:
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    fn = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    fn.argtypes = [
        ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    fn.restype = wintypes.BOOL
    in_blob, in_buf = _make_blob(plain)
    ent_blob, ent_buf = _make_blob(ENTROPY)
    out_blob = _DATA_BLOB()
    ok = fn(ctypes.byref(in_blob), None, ctypes.byref(ent_blob), None, None, 0,
            ctypes.byref(out_blob))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def put_secret(profile_name: str, value: str) -> dict:
    """Store a key and return the reference to persist in the profile."""
    value = (value or "").strip()
    if not value:
        raise ValueError("密钥不能为空")
    if sys.platform == "win32":
        try:
            enc = _dpapi_transform(value.encode("utf-8"), True)
            return {"kind": "dpapi-v1", "value": base64.b64encode(enc).decode("ascii")}
        except Exception:
            pass  # fall through to keyring / plaintext
    try:
        import keyring  # type: ignore
        keyring.set_password(SERVICE, profile_name, value)
        return {"kind": "keyring", "service": SERVICE, "account": profile_name}
    except Exception:
        return {"kind": "plain", "value": value}


def get_secret(profile: dict) -> str | None:
    """Read a key back. Never log or print the returned value."""
    ref = profile.get("secret") or {}
    kind = ref.get("kind")
    if kind == "env":
        # Hosted agents cannot run the local console; the platform secret store
        # exposes the key as an environment variable instead.
        return (os.environ.get(ref.get("name") or "UIG_API_KEY") or "").strip() or None
    if kind == "dpapi-v1" and sys.platform == "win32":
        try:
            raw = base64.b64decode(ref["value"])
            return _dpapi_transform(raw, False).decode("utf-8")
        except Exception:
            return None
    if kind == "keyring":
        try:
            import keyring  # type: ignore
            return keyring.get_password(ref.get("service", SERVICE),
                                        ref.get("account", ""))
        except Exception:
            return None
    if kind == "plain":
        return ref.get("value")
    # Legacy plain field from hand-written configs.
    return profile.get("api_key")


def remove_secret(profile_name: str, profile: dict) -> None:
    ref = profile.get("secret") or {}
    if ref.get("kind") == "keyring":
        try:
            import keyring  # type: ignore
            keyring.delete_password(ref.get("service", SERVICE),
                                    ref.get("account", profile_name))
        except Exception:
            pass
