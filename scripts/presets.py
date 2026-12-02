"""Official size / aspect-ratio presets for OpenAI and Gemini image models.

The skill uses these presets only when the user does not give an explicit size
or aspect ratio. Explicit values always win. All data is derived from the
official docs linked in references/model-presets.md.
"""
from __future__ import annotations

import math
import re
from typing import Any

from common import image_dimensions

RATIOS_14 = [
    "1:1", "1:4", "1:8", "2:3", "3:2", "3:4", "4:1", "4:3",
    "4:5", "5:4", "8:1", "9:16", "16:9", "21:9",
]
# Gemini 3 Pro / 2.5 Flash Image do not support the four ultra-wide ratios.
RATIOS_10 = [r for r in RATIOS_14 if r not in ("1:4", "4:1", "1:8", "8:1")]
# OpenAI's arbitrary-resolution models accept any ratio from 1:3 to 3:1.
RATIOS_OPENAI = [
    "1:3", "1:2", "2:3", "3:4", "4:5", "5:4",
    "4:3", "3:2", "2:1", "16:9", "9:16", "21:9", "1:1", "3:1",
]

OPENAI_STANDARD_SIZES = ["1024x1024", "1536x1024", "1024x1536"]

# Pixel budgets by tier; the 4K value is OpenAI's official upper bound.
TIER_PIXELS = {
    "0.5K": 655360,   # clamped to the official minimum pixel count
    "1K": 1048576,
    "2K": 4194304,
    "4K": 8294400,
}
# Official popular sizes win over a generic derivation where one exists.
TIER_SPECIALS = {
    "4K": {"1:1": "2880x2880", "16:9": "3840x2160", "9:16": "2160x3840"},
    "2K": {"1:1": "2048x2048", "16:9": "2048x1152", "9:16": "1152x2048"},
    "1K": {"1:1": "1024x1024", "16:9": "1536x864", "9:16": "864x1536"},
}


def _preset(*keys: str, **kwargs: Any) -> dict[str, Any]:
    item: dict[str, Any] = {"keys": tuple(k.lower() for k in keys)}
    item.update(kwargs)
    return item


OPENAI_PRESETS = [
    _preset(
        "gpt-image-2.6-sunburst", "gpt-image-2.6-flare",
        "gpt-image-2.5-sunburst", "gpt-image-2.5-flare",
        "gpt-image-2.5-sunburst-2026-09-08", "gpt-image-2.5-flare-2026-09-08",
        "gpt-image-2", "gpt-image-2-2026-04-21",
        label="GPT Image 2.x (arbitrary resolution)",
        arbitrary=True, ratios=RATIOS_OPENAI, sizes=OPENAI_STANDARD_SIZES,
        max_edge=3840, max_pixels=8294400, min_pixels=655360,
    ),
    _preset(
        "gpt-image-1.5", "gpt-image-1-mini", "chatgpt-image-latest",
        label="GPT Image 1.x / chatgpt-image-latest",
        arbitrary=False, ratios=["1:1", "3:2", "2:3"], sizes=OPENAI_STANDARD_SIZES,
    ),
    _preset(
        "dall-e-3", label="DALL-E 3 (retired)",
        arbitrary=False, ratios=["1:1", "16:9", "9:16"],
        sizes=["1024x1024", "1792x1024", "1024x1792"],
    ),
    _preset(
        "dall-e-2", label="DALL-E 2 (retired)",
        arbitrary=False, ratios=["1:1"], sizes=["256x256", "512x512", "1024x1024"],
    ),
    _preset(
        "__generic__", label="OpenAI-compatible gateway (generic)",
        arbitrary=True, ratios=RATIOS_OPENAI, sizes=OPENAI_STANDARD_SIZES,
        max_edge=3840, max_pixels=8294400, min_pixels=655360,
    ),
]

GEMINI_PRESETS = [
    _preset(
        "gemini-nano-banana-2.1", label="Nano Banana 2.1",
        resolutions=["1K", "2K", "4K"], ratios=RATIOS_14, api_default="1K",
    ),
    _preset(
        "gemini-3.1-flash-image", "gemini-nano-banana-2", label="Nano Banana 2",
        resolutions=["0.5K", "1K", "2K", "4K"], ratios=RATIOS_14, api_default="1K",
    ),
    _preset(
        "gemini-3.1-flash-lite-image", "gemini-nano-banana-2-lite",
        label="Nano Banana 2 Lite",
        resolutions=["1K"], ratios=RATIOS_14, api_default="1K",
    ),
    _preset(
        "gemini-3-pro-image", "gemini-nano-banana-pro",
        "nano-banana-pro-vip", "nano-banana-pro-cl", "nano-banana-pro-vt",
        label="Nano Banana Pro",
        resolutions=["1K", "2K", "4K"], ratios=RATIOS_10, api_default="1K",
    ),
    _preset(
        "gemini-2.5-flash-image", "gemini-2.5-flash-image-preview",
        "gemini-nano-banana", label="Nano Banana (legacy)",
        resolutions=["1K"], ratios=RATIOS_10, api_default="1K",
    ),
    _preset(
        "__generic__", label="Gemini image model (generic)",
        resolutions=["1K", "2K", "4K"], ratios=RATIOS_14, api_default="1K",
    ),
]

# Model data belongs to the model, NOT to the transport protocol. A nano-banana
# model stays a nano-banana model whether it is reached via Gemini native, a
# grsai task API, or an OpenAI-compatible gateway. Each preset carries a style:
#   pixel -> express size as WxH (GPT/DALL-E family)
#   tier  -> express size as aspectRatio + imageSize tier (Nano Banana family)
for _p in OPENAI_PRESETS:
    _p["style"] = "pixel"
for _p in GEMINI_PRESETS:
    _p["style"] = "tier"
ALL_PRESETS = OPENAI_PRESETS + GEMINI_PRESETS

GEMINI_ALIASES = {
    "gemini-nano-banana-2.1": "gemini-nano-banana-2.1",
    "nano-banana-2.1": "gemini-nano-banana-2.1",
    "gemini-nano-banana-2": "gemini-3.1-flash-image",
    "nano-banana-2": "gemini-3.1-flash-image",
    "gemini-nano-banana-2-lite": "gemini-3.1-flash-lite-image",
    "nano-banana-2-lite": "gemini-3.1-flash-lite-image",
    "gemini-nano-banana-pro": "gemini-3-pro-image",
    "nano-banana-pro": "gemini-3-pro-image",
    "nano-banana-pro-vip": "gemini-3-pro-image",
    "nano-banana-pro-cl": "gemini-3-pro-image",
    "gemini-nano-banana": "gemini-2.5-flash-image",
    "nano-banana": "gemini-2.5-flash-image",
}

RESOLUTION_ALIASES = {
    "0.5K": "0.5K", "512": "0.5K", "512PX": "0.5K",
    "1K": "1K", "1024": "1K",
    "2K": "2K", "2048": "2K",
    "4K": "4K", "4096": "4K",
}
GEMINI_API_SIZE = {"0.5K": "512", "1K": "1K", "2K": "2K", "4K": "4K"}
# Gemini's published square-pixel examples imply a long-edge convention for
# non-square ratios (4K = 4096 long edge). Used to size outpaint canvases.
TIER_LONG_EDGE = {"0.5K": 512, "1K": 1024, "2K": 2048, "4K": 4096}


def _norm_model(model: str | None) -> str:
    value = (model or "").strip().lower()
    if value.startswith("models/"):
        value = value[len("models/"):]
    return GEMINI_ALIASES.get(value, value)


def match_model(model: str | None, *, protocol: str | None = None) -> dict[str, Any]:
    """Return the official preset for a model name, independent of protocol.

    Model data (ratios, resolutions) is a property of the model itself. Protocol
    only decides how the request is transmitted; it never selects the preset.
    `protocol` is used only as a last-resort hint for completely unknown model
    names, where no model-specific data exists to look up.
    """
    value = _norm_model(model)
    # Sort by the longest *matching* key so gpt-image-2 does not swallow
    # gpt-image-2.5, and a short legacy alias cannot swallow Nano Banana 2.1.
    candidates: list[tuple[int, dict[str, Any]]] = []
    for preset in ALL_PRESETS:
        if "__generic__" in preset["keys"]:
            continue
        matches = [k for k in preset["keys"] if k == value or k in value]
        if matches:
            candidates.append((max(len(k) for k in matches), preset))
    if candidates:
        # Longest model key wins; on a tie prefer the more specific style order.
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]
    # Truly unknown model: fall back to a generic preset, using protocol only
    # as a hint for which expression style the gateway is likely to accept.
    if protocol == "openai":
        return OPENAI_PRESETS[-1]
    return GEMINI_PRESETS[-1]


def ratio_value(ratio: str) -> float:
    a, b = ratio.split(":", 1)
    return int(a) / int(b)


def _nearest_ratio(width: int, height: int, ratios: list[str]) -> str:
    target = width / height
    return min(ratios, key=lambda r: abs(math.log(target / ratio_value(r))))


def _size_tuple(value: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"(\d+)\s*[x×]\s*(\d+)", value.strip(), re.I)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _valid_openai_size(width: int, height: int, preset: dict[str, Any]) -> bool:
    if width % 16 or height % 16:
        return False
    if max(width, height) > preset["max_edge"]:
        return False
    pixels = width * height
    if not preset["min_pixels"] <= pixels <= preset["max_pixels"]:
        return False
    return 1 / 3 <= width / height <= 3


def _snap_openai_size(ratio: str, preset: dict[str, Any], tier: str = "4K") -> str:
    """Largest official-constraint-compliant size for a ratio and tier."""
    special = TIER_SPECIALS.get(tier, {}).get(ratio)
    if special:
        return special
    rw, rh = (int(v) for v in ratio.split(":", 1))
    budget = min(TIER_PIXELS.get(tier, preset["max_pixels"]), preset["max_pixels"])
    budget = max(budget, preset["min_pixels"])
    scale = min(math.sqrt(budget / (rw * rh)),
                preset["max_edge"] / max(rw, rh))
    w = max(16, int(round(rw * scale / 16)) * 16)
    h = max(16, int(round(rh * scale / 16)) * 16)
    while w * h > preset["max_pixels"] or w > preset["max_edge"] or h > preset["max_edge"]:
        if w > 16 and (w >= h or h <= 16):
            w -= 16
        elif h > 16:
            h -= 16
        else:
            break
    while w * h < preset["min_pixels"]:
        if w >= h and w < preset["max_edge"]:
            w += 16
        elif h < preset["max_edge"]:
            h += 16
        else:
            break
    return f"{w}x{h}"


def _nearest_standard_size(ratio: str, sizes: list[str]) -> str:
    def score(value: str) -> tuple[float, int]:
        dims = _size_tuple(value)
        if not dims:
            return (999.0, 0)
        w, h = dims
        return (abs(math.log(ratio_value(ratio) / (w / h))), -(w * h))

    return min(sizes, key=score)


def _reference_dims(reference_images: list[bytes] | None) -> tuple[int, int] | None:
    for data in reference_images or []:
        dims = image_dimensions(data)
        if dims and dims[0] > 0 and dims[1] > 0:
            return dims
    return None


def _resolution_token(value: str | None) -> str | None:
    if not value:
        return None
    return RESOLUTION_ALIASES.get(str(value).strip().upper())


def _highest(resolutions: list[str]) -> str:
    order = ["0.5K", "1K", "2K", "4K"]
    return max(resolutions, key=lambda r: order.index(r) if r in order else -1)


def resolve_layout(protocol: str, model: str | None, *, size: str | None = None,
                   aspect: str | None = None,
                   reference_images: list[bytes] | None = None) -> dict[str, Any]:
    """Pick official size/aspect values, honoring explicit flags first."""
    preset = match_model(model, protocol=protocol)
    notes: list[str] = []
    ref = _reference_dims(reference_images)
    explicit = bool(size) or bool(aspect)
    style = preset["style"]

    if style == "pixel":
        ratios = preset["ratios"]
        if size and str(size).strip().lower() == "auto" and not aspect:
            return {
                "protocol": protocol, "model": model or "",
                "model_preset": preset["label"], "size": "auto", "aspect": None,
                "ratio": None, "resolution": "auto", "source": "explicit",
                "reference_size": list(ref) if ref else None, "notes": notes,
            }

        if aspect:
            ratio = str(aspect).strip()
            if ratio not in ratios:
                nearest = _nearest_ratio(int(ratio_value(ratio) * 1000), 1000, ratios) \
                    if re.fullmatch(r"\d+\s*:\s*\d+", ratio) else "1:1"
                notes.append(f"比例 {ratio} 不在官方预设中，已就近匹配 {nearest}")
                ratio = nearest
        elif ref:
            ratio = _nearest_ratio(ref[0], ref[1], ratios)
        else:
            ratio = "1:1"

        dims = _size_tuple(size or "")
        tier = _resolution_token(size)
        if dims:
            w, h = dims
            if preset["arbitrary"] and _valid_openai_size(w, h, preset):
                chosen = f"{w}x{h}"
                tier = "custom"
            elif preset["arbitrary"]:
                notes.append("指定尺寸超出官方约束，已按 4K 上限就近调整")
                chosen = _snap_openai_size(
                    _nearest_ratio(w, h, ratios), preset, "4K")
                tier = "4K"
            else:
                chosen = _nearest_standard_size(
                    _nearest_ratio(w, h, ratios), preset["sizes"])
                notes.append("该模型仅支持官方标准尺寸，已就近匹配")
                tier = "standard"
        elif tier or not size:
            tier = tier or "4K"
            if preset["arbitrary"]:
                chosen = _snap_openai_size(ratio, preset, tier)
            else:
                chosen = _nearest_standard_size(ratio, preset["sizes"])
                notes.append("该模型不支持自定义尺寸，已匹配官方标准尺寸")
                tier = "standard"
        else:
            chosen = str(size)

        return {
            "protocol": protocol, "model": model or "",
            "model_preset": preset["label"], "style": style,
            "size": chosen, "aspect": None,
            "ratio": ratio, "resolution": tier,
            "source": "explicit" if explicit else ("reference" if ref else "default"),
            "reference_size": list(ref) if ref else None, "notes": notes,
        }

    # Gemini native: send imageConfig.aspectRatio + imageConfig.imageSize.
    ratios = preset["ratios"]
    if aspect:
        ratio = str(aspect).strip()
        if ratio not in ratios:
            m = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)\s*", ratio)
            nearest = _nearest_ratio(int(m.group(1)), int(m.group(2)), ratios) \
                if m else "1:1"
            notes.append(f"比例 {ratio} 不在官方预设中，已就近匹配 {nearest}")
            ratio = nearest
    elif ref:
        ratio = _nearest_ratio(ref[0], ref[1], ratios)
    else:
        ratio = "1:1"

    requested = _resolution_token(size)
    if size and str(size).strip().lower() == "auto":
        resolution = preset["api_default"]
        notes.append("auto 已按该模型的官方默认分辨率处理")
    else:
        resolution = requested or "4K"
        if resolution not in preset["resolutions"]:
            fallback = _highest(preset["resolutions"])
            notes.append(f"{resolution} 不受该模型支持，已降为 {fallback}")
            resolution = fallback

    return {
        "protocol": protocol, "model": model or "",
        "model_preset": preset["label"], "style": style,
        "size": GEMINI_API_SIZE[resolution],
        "aspect": ratio, "ratio": ratio, "resolution": resolution,
        "source": "explicit" if explicit else ("reference" if ref else "default"),
        "reference_size": list(ref) if ref else None, "notes": notes,
    }


def target_ratio(model: str | None, *, aspect: str | None = None,
                 source_size: tuple[int, int] | None = None) -> tuple[str, list[str]]:
    """Choose the official ratio for an outpaint canvas.

    Explicit aspect wins; otherwise derive from the source image when given.
    """
    preset = match_model(model)
    ratios = preset["ratios"]
    notes: list[str] = []
    if aspect:
        ratio = str(aspect).strip()
        if ratio not in ratios:
            m = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)\s*", ratio)
            nearest = _nearest_ratio(int(m.group(1)), int(m.group(2)), ratios) \
                if m else "1:1"
            notes.append(f"比例 {ratio} 不在官方预设中，已就近匹配 {nearest}")
            ratio = nearest
        return ratio, notes
    if source_size and source_size[0] > 0 and source_size[1] > 0:
        return _nearest_ratio(source_size[0], source_size[1], ratios), notes
    return "1:1", notes


def official_pixels(model: str | None, ratio: str, tier: str | None) -> tuple[int, int]:
    """Return the pixel size of the official canvas for a ratio + tier.

    pixel-style models: cap by official edge/pixel limits (4K budget).
    tier-style models: long edge from Google's K convention, short edge derived
    from the ratio and aligned to 16 px.
    """
    preset = match_model(model)
    if preset["style"] == "pixel":
        if not preset.get("arbitrary"):
            # Standard-size-only models have no pixel/edge limits to snap to.
            return _size_tuple(_nearest_standard_size(ratio, preset["sizes"]))  # type: ignore[return-value]
        return _size_tuple(_snap_openai_size(ratio, preset, tier or "4K"))  # type: ignore[return-value]
    token = (_resolution_token(tier) or "4K").upper()
    if token not in preset["resolutions"]:
        token = _highest(preset["resolutions"])
    long_edge = TIER_LONG_EDGE[token]
    rw, rh = (int(v) for v in ratio.split(":", 1))
    if rw >= rh:
        w = long_edge
        h = max(16, int(round(long_edge * rh / rw / 16)) * 16)
    else:
        h = long_edge
        w = max(16, int(round(long_edge * rw / rh / 16)) * 16)
    return w, h
