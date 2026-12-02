"""Common backend contract."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class GeneratedImage:
    data: bytes
    mime: str
    revised_prompt: str | None = None


class BaseBackend:
    protocol = "base"

    def auth_headers(self, key: str) -> dict[str, str]:
        raise NotImplementedError

    def list_models(self, profile: dict[str, Any], key: str) -> list[str]:
        raise NotImplementedError

    def generate(self, profile: dict[str, Any], key: str, *, prompt: str,
                 size: str = "auto", quality: str | None = None,
                 aspect: str | None = None, n: int = 1,
                 output_format: str = "png", timeout: int = 180) -> list[GeneratedImage]:
        raise NotImplementedError

    def edit(self, profile: dict[str, Any], key: str, *, prompt: str,
             images: list[bytes], mask: bytes | None = None,
             size: str = "auto", quality: str | None = None,
             aspect: str | None = None, n: int = 1,
             output_format: str = "png", timeout: int = 180) -> list[GeneratedImage]:
        raise NotImplementedError
