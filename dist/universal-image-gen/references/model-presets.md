# Official image size / aspect-ratio presets

Every value below comes from official provider documentation, checked on **2026-12-02**. The skill ships these as presets in `scripts/presets.py`; no network lookup is needed at generation time.

## Sources

- OpenAI — [Create image API reference](https://developers.openai.com/api/reference/resources/images/methods/generate/)
- OpenAI — [Image generation guide](https://developers.openai.com/api/docs/guides/image-generation)
- Google — [Nano Banana image generation (generateContent)](https://aistudio.google.com/docs/image-generation.md?generate-content=true)
- Google — [Gemini Nano Banana 2.1](https://aistudio.google.com/docs/models/gemini-nano-banana-2.1.md)
- Google — [Gemini 3.1 Flash Image / Nano Banana 2](https://aistudio.google.com/docs/models/gemini-3.1-flash-image.md)
- Google — [Gemini 3.1 Flash-Lite Image / Nano Banana 2 Lite](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite-image.md)
- Google — [Gemini 3 Pro Image / Nano Banana Pro](https://aistudio.google.com/docs/models/gemini-3-pro-image.md)
- Google — [Gemini 2.5 Flash Image / Nano Banana](https://aistudio.google.com/docs/models/gemini-2.5-flash-image.md)

## OpenAI / GPT image models

### Model groups

| Group | Model strings | Size capability |
|---|---|---|
| Arbitrary resolution | `gpt-image-2`, `gpt-image-2-2026-04-21`, `gpt-image-2.5-sunburst`, `gpt-image-2.5-sunburst-2026-09-08`, `gpt-image-2.5-flare`, `gpt-image-2.5-flare-2026-09-08`, `gpt-image-2.6-sunburst`, `gpt-image-2.6-flare` | `WIDTHxHEIGHT` within the constraints below |
| Standard sizes only | `gpt-image-1-mini`, `gpt-image-1.5`, `chatgpt-image-latest` | `1024x1024`, `1536x1024`, `1024x1536`, `auto` |
| Retired | `gpt-image-1` (shut down 2026-10-23), `dall-e-2`, `dall-e-3` | Legacy sizes retained for compatibility |

The API reference explicitly names the `gpt-image-2` / `2.5` models as accepting arbitrary resolutions; the image generation guide states the same constraints for Sunburst and Flare in both `2.5` and `2.6`. The skill therefore treats `2.6` as arbitrary-resolution capable.

### Official popular sizes

| Size | Label |
|---|---|
| `1024x1024` | square |
| `1536x1024` | landscape |
| `1024x1536` | portrait |
| `2048x2048` | 2K square |
| `2048x1152` | 2K landscape |
| `3840x2160` | 4K landscape |
| `2160x3840` | 4K portrait |
| `auto` | API default |

### Official size constraints

- Width and height must be multiples of **16**.
- Long edge / short edge must be at most **3:1** (accepted ratios `1:3` … `3:1`).
- Maximum edge length: **3840 px**.
- Total pixels: **655,360 – 8,294,400** (the upper bound is the official 4K pixel budget).
- Resolutions above `2560x1440` are experimental for GPT-Image-2.5.

Skill-side derivation of **4K**:

| Ratio | Skill size | Basis |
|---|---|---|
| `1:1` | `2880x2880` | Largest square within the 8,294,400-pixel / 3840-edge limits |
| `16:9` | `3840x2160` | Official popular 4K landscape size |
| `9:16` | `2160x3840` | Official popular 4K portrait size |
| Other `1:3`–`3:1` ratios | Largest 16-aligned size within the same limits | Derived from the official constraints |

This is why the skill's "1:1 + 4K" default becomes `2880x2880` for GPT models, not `4096x4096`.

## Gemini / Nano Banana models

### Model support matrix

| Model ID | Alias recognized by skill | Resolutions | Aspect ratios | Official default |
|---|---|---|---|---|
| `gemini-nano-banana-2.1` | `gemini-nano-banana-2.1`, `nano-banana-2.1` | `1K`, `2K`, `4K` | 14 | `1K` |
| `gemini-3.1-flash-image` | `gemini-nano-banana-2`, `nano-banana-2` | `0.5K`, `1K`, `2K`, `4K` | 14 | `1K` |
| `gemini-3.1-flash-lite-image` | `gemini-nano-banana-2-lite`, `nano-banana-2-lite` | `1K` only (2K/4K unsupported) | 14 | `1K` |
| `gemini-3-pro-image` | `gemini-nano-banana-pro`, `nano-banana-pro`, `nano-banana-pro-vip`, `nano-banana-pro-cl` | `1K`, `2K`, `4K` | 10 | `1K` |
| `gemini-2.5-flash-image` | `gemini-nano-banana`, `nano-banana`, `gemini-2.5-flash-image-preview` | `1K` only | 10 | `1K` |

Square-pixel examples published by Google: `1K = 1024x1024`, `2K = 2048x2048`, `4K = 4096x4096`; `0.5K = 512px`. The `imageSize` value for 0.5K is the literal string `512` (not `0.5K` or `512K`), and `K` must be uppercase.

### Aspect ratios

14 ratios (Nano Banana 2.1 / 2 / 2 Lite):

```text
1:1  1:4  1:8  2:3  3:2  3:4  4:1  4:3  4:5  5:4  8:1  9:16  16:9  21:9
```

10 ratios (Nano Banana Pro / original Nano Banana) — the four ultra-wide ratios are excluded:

```text
1:1  2:3  3:2  3:4  4:3  4:5  5:4  9:16  16:9  21:9
```

### REST shape

```json
{
  "generationConfig": {
    "responseModalities": ["TEXT", "IMAGE"],
    "imageConfig": {
      "aspectRatio": "1:1",
      "imageSize": "4K"
    }
  }
}
```

Official docs do **not** state that a reference image implicitly forces the output ratio. The skill therefore applies the reference-image rule below as its own convenience behavior, while still sending an explicit `aspectRatio`.

## Matching rules used by the skill

### The preset comes from the MODEL, not the protocol

A model's official data (ratios, resolution tiers) belongs to the model itself.
`nano-banana-pro` is a Nano Banana Pro model whether you reach it through
Gemini native, a grsai task API, or an OpenAI-compatible gateway — so it always
resolves to `aspectRatio=1:1` + `imageSize=4K` (4096x4096), never a GPT-style
`2880x2880`. Conversely `gpt-image-2` stays pixel-style (`2880x2880`) under any
protocol label. Protocol only decides **how the request is transmitted**:
`pixel` style sends `size=WxH`; `tier` style sends ratio + resolution tier.

The only case where protocol is consulted for presets is a completely unknown
model name with no official data to look up — then a generic preset matching
the gateway's expression style is used as a last resort.

### Value priority

Priority: **explicit user value > reference image > default**.

1. `--size` and/or `--aspect` given: use them. Unsupported values are snapped to the nearest official preset and reported in the JSON `layout.notes`.
2. No explicit value, but `--image` points to a readable image:
   - read its pixel dimensions from PNG/JPEG/WebP/GIF headers;
   - choose the nearest **official** ratio by log-ratio distance;
   - keep 4K as the resolution tier, or the highest tier the model supports.
3. No explicit value and no reference image: `1:1` + `4K`.
4. If the chosen model cannot do 4K (for example `gemini-3.1-flash-lite-image` or GPT standard-size-only models), fall back to the highest officially supported size and say so in `layout.notes`.

The JSON report includes a `layout` object with the chosen `size`, `aspect`,
`resolution`, `model_preset`, `style`, `source`, `reference_size`, and any
fallback `notes`.

### Outpaint canvas size

The `expand` command uses this same table to compute an official-size canvas:

- pixel-style models: `_snap_openai_size(ratio, preset, tier)` — the largest
  16-aligned size within the model's official edge / pixel limits.
- tier-style models: long edge from the K convention (`4K = 4096`, `2K = 2048`,
  `1K = 1024`), short edge derived from the official ratio and aligned to 16 px.
  Examples: 1:1 4K = `4096x4096`, 16:9 4K = `4096x2304`.

If the source image exceeds the canvas, it is scaled down proportionally so the
scaled source plus the reserved `--pad` band still fits. The exact geometry is
reported in the JSON `outpaint` object. See [editing.md](editing.md) for the
full algorithm and worked examples.

## Gateway quirk: grsai + nano-banana

grsai's OpenAI-compatible `/v1/images/generations` endpoint **silently ignores**
`size` / `imageSize` / `aspectRatio` for nano-banana models and returns arbitrary
~1K images (observed 1024x1024, 1102x960, 1424x752 regardless of the value sent).
Its native async task API does honour them.

The skill therefore auto-routes: a profile with an OpenAI protocol, a grsai
base URL (`grsai.dakka.com.cn` / `grsaiapi.com`), and a `nano-banana*` model is
sent through the native `/v1/api/generate` + `/v1/api/result` backend. Your saved
profile and protocol setting stay unchanged; the JSON report shows
`protocol: "grsai"`, `configured_protocol: "openai"`, and `routed: true`.
GPT models and non-grsai gateways are unaffected. The native backend retries
transient TLS drops and fails over between grsai's CN/global nodes.
