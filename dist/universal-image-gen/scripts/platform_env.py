"""Zero-config detection of credentials the host platform already injected.

Many hosted agents ship an OpenAI-compatible gateway and expose its key as
`OPENAI_API_KEY` (often with `OPENAI_BASE_URL`). When that exists there is
nothing to configure at all: the skill can just use it.

This is deliberately narrow. Only well-known, unambiguous image-capable
variables are considered, the value is never printed, and the whole path can
be switched off with `UIG_NO_PLATFORM_ENV=1`.
"""
from __future__ import annotations

import os

DISABLE = "UIG_NO_PLATFORM_ENV"

DEFAULT_BASE = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com",
}

# (protocol, key variable, base-url variable, model variables)
CANDIDATES = (
    ("openai", "OPENAI_API_KEY", "OPENAI_BASE_URL",
     ("OPENAI_IMAGE_MODEL", "OPENAI_MODEL")),
    ("gemini", "GEMINI_API_KEY", None, ("GEMINI_IMAGE_MODEL", "GEMINI_MODEL")),
)


def disabled() -> bool:
    return (os.environ.get(DISABLE) or "").strip().lower() in ("1", "true", "yes", "on")


def _active() -> tuple[str, str, str, str] | None:
    """Return (protocol, key_env, base_url, model) for the first usable pair."""
    if disabled():
        return None
    for protocol, key_var, base_var, model_vars in CANDIDATES:
        if not (os.environ.get(key_var) or "").strip():
            continue
        base = (os.environ.get(base_var) or "").strip() if base_var else ""
        base = (base or DEFAULT_BASE[protocol]).rstrip("/")
        model = ""
        for var in model_vars:
            model = (os.environ.get(var) or "").strip()
            if model:
                break
        return protocol, key_var, base, model
    return None


def from_env() -> dict | None:
    """Return an in-memory profile backed by platform-injected variables."""
    found = _active()
    if not found:
        return None
    protocol, key_var, base, model = found
    return {
        "name": f"platform-{protocol}",
        "protocol": protocol,
        "base_url": base,
        "default_model": model,
        "models": [],
        "secret": {"kind": "env", "name": key_var},
        "created_at": "",
        "extra": {},
        "source": "platform-env",
    }


def describe() -> dict:
    """Non-secret status, safe to print into a chat transcript."""
    found = _active()
    return {
        "available": bool(found),
        "disabled": disabled(),
        "detected": (
            {"protocol": found[0], "key_variable": found[1],
             "base_url": found[2], "model": found[3] or None}
            if found else None
        ),
        "checked": [{"protocol": p, "key": k, "base_url": b}
                    for p, k, b, _ in CANDIDATES],
    }
