"""Protocol backends. Both speak a tiny common interface."""
from .base import BaseBackend, GeneratedImage
from .openai_gateway import OpenAIGatewayBackend
from .gemini_native import GeminiNativeBackend

BACKENDS = {
    "openai": OpenAIGatewayBackend,
    "gemini": GeminiNativeBackend,
}


def get_backend(protocol: str) -> BaseBackend:
    key = (protocol or "openai").lower()
    if key not in BACKENDS:
        raise ValueError(f"未知协议 {protocol!r}，可选：{', '.join(BACKENDS)}")
    return BACKENDS[key]()
