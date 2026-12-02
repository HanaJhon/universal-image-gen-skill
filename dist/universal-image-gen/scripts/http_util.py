"""Minimal HTTP helpers (stdlib only). No keys are ever logged."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid

DEFAULT_TIMEOUT = 180


def _safe_error(exc: Exception, body: bytes = b"") -> str:
    status = getattr(exc, "code", "")
    text = body.decode("utf-8", "replace")[:600] if body else str(exc)
    # Redact anything that looks like a key/token that an upstream echoed back.
    for marker in ("Bearer ", "x-goog-api-key", "api_key", "apiKey"):
        idx = text.lower().find(marker.lower())
        if idx >= 0:
            text = text[:idx] + "[redacted]"
            break
    return f"HTTP {status}: {text}" if status else text


def request_json(url: str, *, method: str = "GET", headers: dict | None = None,
                 data: bytes | None = None, timeout: int = DEFAULT_TIMEOUT) -> dict:
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_safe_error(exc, exc.read())) from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"网络请求失败：{exc.reason}") from None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"上游返回的不是合法 JSON：{raw[:200]!r}") from exc


def request_bytes(url: str, *, headers: dict | None = None,
                  timeout: int = DEFAULT_TIMEOUT) -> bytes:
    req = urllib.request.Request(url, method="GET", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_safe_error(exc, exc.read())) from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"下载失败：{exc.reason}") from None


def build_multipart(fields: dict[str, str],
                    files: list[tuple[str, str, bytes]]) -> tuple[bytes, str]:
    boundary = "----UniversalImageGen" + uuid.uuid4().hex
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks += [
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode(),
            str(value).encode("utf-8") + b"\r\n",
        ]
    for name, filename, payload in files:
        chunks += [
            f"--{boundary}\r\n".encode(),
            (f'Content-Disposition: form-data; name="{name}"; '
             f'filename="{filename}"\r\n').encode(),
            b"Content-Type: application/octet-stream\r\n\r\n",
            payload + b"\r\n",
        ]
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"
