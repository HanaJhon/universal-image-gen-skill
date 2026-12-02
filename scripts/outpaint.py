"""Outpaint (expand) preprocessing.

The expanded image must end at an official model size. When the source image is
larger than the official canvas, it is scaled down proportionally so that it
fits inside the canvas *and* still leaves room for the padded (repainted) band;
when it already fits, it is kept at native size. The source is then centered on
the official-size canvas and masks are generated for the surrounding band.

Mask conventions (same as references/editing.md):
  OpenAI-compatible /images/edits : transparent = repaint, opaque = keep.
  Gemini / grsai native           : white = repaint, black = keep.
"""
from __future__ import annotations

import io
from typing import Any

try:
    from PIL import Image
except ImportError as exc:  # pragma: no cover
    raise RuntimeError(
        "扩图需要 Pillow：请先执行 pip install Pillow"
    ) from exc

import presets
from common import image_dimensions


def parse_pad(value: str | float | None) -> float:
    """Parse padding as a fraction of each canvas edge (0 < f < 0.5).

    Accepts both ``0.2`` and ``20%``. Default is 0.15 (15% per side).
    """
    if value is None or value == "":
        return 0.15
    text = str(value).strip()
    if text.endswith("%"):
        fraction = float(text[:-1]) / 100.0
    else:
        fraction = float(text)
    if not 0 < fraction < 0.5:
        raise RuntimeError(f"--pad 必须是 0 到 0.5 之间的小数（或百分数），收到 {value!r}")
    return fraction


def _to_png(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def build_canvas(source: bytes, model: str | None, *, ratio: str,
                 tier: str | None, pad: float, protocol: str) -> dict[str, Any]:
    """Build the official-size canvas + protocol-correct mask for an outpaint.

    All geometry lives in one place so the caller can report exactly what was
    sent upstream.
    """
    dims = image_dimensions(source)
    if not dims:
        raise RuntimeError("无法读取原图尺寸：仅支持 PNG/JPEG/WebP/GIF")
    src_w, src_h = dims
    canvas_w, canvas_h = presets.official_pixels(model, ratio, tier)

    # Space reserved for the repainted band on each side.
    band_w = max(1, int(canvas_w * pad))
    band_h = max(1, int(canvas_h * pad))
    # Source must fit in the inner rectangle with room left for the band.
    inner_w = max(1, canvas_w - 2 * band_w)
    inner_h = max(1, canvas_h - 2 * band_h)

    scale = min(1.0, inner_w / src_w, inner_h / src_h)
    placed_w = max(1, int(round(src_w * scale)))
    placed_h = max(1, int(round(src_h * scale)))
    # Rounding can overshoot by one pixel; clamp without changing the ratio
    # meaningfully (the logo/pixels are still proportionally scaled).
    placed_w = min(placed_w, inner_w)
    placed_h = min(placed_h, inner_h)
    x = (canvas_w - placed_w) // 2
    y = (canvas_h - placed_h) // 2

    src_img = Image.open(io.BytesIO(source)).convert("RGB")
    if (placed_w, placed_h) != (src_w, src_h):
        src_img = src_img.resize((placed_w, placed_h), Image.LANCZOS)

    # Canvas keeps the original at native colors; the band is a neutral dark
    # placeholder that the model will repaint (mask marks it explicitly).
    canvas = Image.new("RGB", (canvas_w, canvas_h), (16, 16, 16))
    canvas.paste(src_img, (x, y))

    if protocol == "openai":
        # Transparent band = repaint, opaque source = keep.
        mask = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        mask.paste((255, 255, 255, 255), (x, y, x + placed_w, y + placed_h))
        mask_convention = "transparent=repaint"
    else:
        # White band = repaint, black source = keep.
        mask = Image.new("L", (canvas_w, canvas_h), 255)
        mask.paste(0, (x, y, x + placed_w, y + placed_h))
        mask_convention = "white=repaint"

    return {
        "canvas": _to_png(canvas),
        "mask": _to_png(mask),
        "meta": {
            "original_size": [src_w, src_h],
            "canvas_size": [canvas_w, canvas_h],
            "placed_size": [placed_w, placed_h],
            "offset": [x, y],
            "pad_fraction": pad,
            "band": [band_w, band_h],
            "scale": round(scale, 6),
            "downscaled": scale < 1.0,
            "mask_convention": mask_convention,
        },
    }
