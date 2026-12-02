# Protocol reference

## OpenAI-compatible gateway (default)

`base_url` is used verbatim and must include the version path.

| Purpose | Request |
|---|---|
| Models | `GET {base_url}/models` → `data[].id` |
| Generate | `POST {base_url}/images/generations` |
| Edit / inpaint | `POST {base_url}/images/edits` (multipart) |

Auth: `Authorization: Bearer <key>` by default. Gateways using another scheme can set `extra.auth_header` and `extra.auth_prefix` in the profile.

Generate body:

```json
{
  "model": "gpt-image-2.5-sunburst",
  "prompt": "...",
  "n": 1,
  "size": "2880x2880",
  "output_format": "png",
  "quality": "high"
}
```

- `response_format: "b64_json"` is added automatically for `dall-e-*` models, or when `extra.force_b64_json` is true. GPT Image models always return base64, so the field is omitted for them.
- Response images may arrive as `data[].b64_json` or `data[].url`; both are supported. URL responses are downloaded with the same auth headers.
- The response bytes are written to disk exactly as received.

Edit multipart fields: `model`, `prompt`, `n`, `size`, `output_format`, optional `quality`; files under `image[]` (repeatable) and `mask`. If an older gateway rejects `image[]`, the CLI automatically retries with the singular `image` field. Override with `extra.edit_image_field` / `extra.edit_mask_field` if needed.

## Gemini native (opt-in)

| Purpose | Request |
|---|---|
| Models | `GET {base}/v1beta/models` → `models[].name` |
| Generate / edit | `POST {base}/v1beta/models/{model}:generateContent` |

Default base: `https://generativelanguage.googleapis.com`. Auth: `x-goog-api-key` header (use `extra.auth_mode: "query"` for proxies that require `?key=`).

```json
{
  "contents": [{"role": "user", "parts": [{"text": "..."}]}],
  "generationConfig": {
    "responseModalities": ["TEXT", "IMAGE"],
    "imageConfig": {"aspectRatio": "1:1", "imageSize": "4K"}
  }
}
```

Image bytes are returned in `candidates[].content.parts[].inlineData.data` (base64) with `mimeType`. If no image comes back, the text parts are surfaced as the error — usually a safety block or a model that does not support image output.

For editing, input images and the mask are sent as additional `inlineData` parts. Gemini has no mask field, so a text instruction plus a white-on-black mask image is used; prepare the mask externally and pass it with `--mask`.

Each `generateContent` call returns one image, so `--n > 1` issues multiple calls.

## Model names change fast

Provider model IDs are not hardcoded as a fixed list. The setup wizard and console fetch the live list from each endpoint. Sensible defaults are suggested (`gpt-image-2.5-sunburst` / `gemini-3.1-flash-image`) but the user picks the actual default model. Once a model is chosen, [model-presets.md](model-presets.md) supplies its official size/ratio/resolution data — keyed by the **model name**, independent of which protocol/profile reaches it.

## grsai native task API (auto-routed)

grsai nodes (`grsai.dakka.com.cn`, `grsaiapi.com`) expose a native async task API in addition to the OpenAI-compatible surface:

| Purpose | Endpoint |
|---|---|
| Submit | `POST {base}/v1/api/generate` — `{model, prompt, images[], aspectRatio, imageSize, replyType:"async"}` |
| Poll | `GET {base}/v1/api/result?id={job_id}` → `status` + `results[].url` |
| Models | `GET {base}/v1/models` (OpenAI surface) |

The OpenAI-compatible `/v1/images/generations` endpoint silently drops size params for nano-banana models, so an OpenAI-protocol profile with a grsai base URL and a `nano-banana*` model is routed to this native API automatically. The report marks it with `protocol: "grsai"`, `configured_protocol: "openai"`, `routed: true`. Native `imageSize: "4K"` + `aspectRatio: "1:1"` produces 4096x4096. Transient TLS errors are retried and grsai's CN/global nodes are used for failover.
