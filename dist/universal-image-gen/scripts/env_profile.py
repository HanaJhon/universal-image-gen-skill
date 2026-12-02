"""Configure the skill from environment variables instead of local files.

Hosted and web-based agents usually cannot do either of the two normal setup
paths: there is no TTY for the hidden-input wizard, and a console bound to
127.0.0.1 inside the vendor's sandbox is not reachable from the user's browser.
Those platforms normally do expose secrets as environment variables, so the
same skill can still run without the key ever being typed into the chat.

Variables:
  UIG_API_KEY    required; the API key itself
  UIG_BASE_URL   endpoint, e.g. https://api.openai.com/v1
  UIG_PROTOCOL   openai (default) or gemini
  UIG_MODEL      default model name
  UIG_PROFILE    display name for this env profile (default env-<protocol>)

This produces an in-memory profile only. Nothing is written to disk, so an
env-configured run never disturbs profiles the user saved locally.
"""
from __future__ import annotations

import os

ENV_KEY = "UIG_API_KEY"
ENV_BASE_URL = "UIG_BASE_URL"
ENV_PROTOCOL = "UIG_PROTOCOL"
ENV_MODEL = "UIG_MODEL"
ENV_NAME = "UIG_PROFILE"

DEFAULT_BASE = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com",
}


def from_env() -> dict | None:
    """Return an env-backed profile, or None when no key is configured."""
    key = (os.environ.get(ENV_KEY) or "").strip()
    if not key:
        return None
    protocol = (os.environ.get(ENV_PROTOCOL) or "openai").strip().lower()
    if protocol not in DEFAULT_BASE:
        protocol = "openai"
    base = (os.environ.get(ENV_BASE_URL) or DEFAULT_BASE[protocol]).strip().rstrip("/")
    return {
        "name": (os.environ.get(ENV_NAME) or f"env-{protocol}").strip(),
        "protocol": protocol,
        "base_url": base,
        "default_model": (os.environ.get(ENV_MODEL) or "").strip(),
        "models": [],
        # secret_store reads the value straight from the environment.
        "secret": {"kind": "env", "name": ENV_KEY},
        "created_at": "",
        "extra": {},
        "source": "env",
    }


def describe() -> dict:
    """Non-secret summary, safe to print into a chat transcript."""
    key = (os.environ.get(ENV_KEY) or "").strip()
    protocol = (os.environ.get(ENV_PROTOCOL) or "openai").strip().lower()
    if protocol not in DEFAULT_BASE:
        protocol = "openai"
    return {
        "configured": bool(key),
        "protocol": protocol if key else None,
        "base_url": (os.environ.get(ENV_BASE_URL) or DEFAULT_BASE[protocol]).strip()
                    if key else None,
        "model": (os.environ.get(ENV_MODEL) or "").strip() or None,
        "key": f"{key[:3]}{'*' * 10}{key[-3:]}" if len(key) > 8 else ("(已设置)" if key else None),
        "variables": [ENV_KEY, ENV_BASE_URL, ENV_PROTOCOL, ENV_MODEL, ENV_NAME],
    }
