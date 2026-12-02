"""Protocol backend registry. All backends live flat in scripts/."""
from backend_base import BaseBackend, GeneratedImage  # noqa: F401
from backend_openai_gateway import OpenAIGatewayBackend
from backend_gemini_native import GeminiNativeBackend
from backend_grsai_native import GrsaiNativeBackend, is_grsai_url, is_nano_model

BACKENDS = {
    "openai": OpenAIGatewayBackend,
    "gemini": GeminiNativeBackend,
    "grsai": GrsaiNativeBackend,
}

# Some OpenAI-protocol gateways (grsai) ignore size params for nano-banana
# models. Route those combinations to the native protocol automatically.
def effective_protocol(profile: dict) -> str:
    configured = (profile.get("protocol") or "openai").lower()
    model = (profile.get("default_model") or "").strip()
    base_url = profile.get("base_url") or ""
    if configured == "openai" and is_grsai_url(base_url) and is_nano_model(model):
        return "grsai"
    return configured


def get_backend(protocol: str) -> BaseBackend:
    key = (protocol or "openai").lower()
    if key not in BACKENDS:
        raise ValueError(f"未知协议 {protocol!r}，可选：{', '.join(BACKENDS)}")
    return BACKENDS[key]()
