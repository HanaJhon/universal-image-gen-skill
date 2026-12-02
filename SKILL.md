---
name: universal-image-gen
description: "Generate and edit images through OpenAI-compatible gateways or Gemini native API, with untouched PNG output shown as an in-conversation preview plus an editing workbench (crop, inpainting brush, outpaint). Use whenever the user asks to 生图/画图/出图/生成图片/文生图/图生图/局部重绘/扩图/裁剪, mentions image generation models (gpt-image, nano-banana, gemini-image, DALL-E, flux), wants to switch image API endpoints or default models, or needs to configure image-generation API keys. Default protocol is the OpenAI-compatible gateway; switch to Gemini native only when the user explicitly asks for it."
license: MIT
compatibility: "Python 3.10+. No third-party packages required. Needs network access to the configured image API."
metadata:
  author: Lochou
  version: "1.0.0"
  protocol_default: openai
---

# Universal Image Gen

One skill, two protocols, original bytes preserved, preview and edits inside the conversation.

`SKILL_DIR` below means the directory containing this `SKILL.md`. Some agents substitute `{baseDir}`; if yours does not, resolve the path yourself and use absolute paths in every command.

## 0. Read this first — key safety

**Never ask the user to paste an API key into the chat.** Anything typed into a chat becomes part of the transcript, and agents cannot reliably redact it afterwards. Instead:

- Preferred: start the localhost console — `python SKILL_DIR/scripts/imagegen.py serve-config` — and open the URL it prints in the preview panel. The user types the key into that browser page. It never reaches the conversation.
- Alternative: `python SKILL_DIR/scripts/setup_wizard.py` in a real terminal. The key is entered with hidden input.
- If the user *already* pasted a key into the chat, tell them plainly: that key is exposed in the transcript and should be revoked/rotated at the provider. Then configure it through one of the two safe paths above. Do not repeat the key back.

Keys are stored with Windows DPAPI or the OS keyring when available; the agent only ever sees a masked summary.

## 1. Decide what to do

| Situation | Action |
|---|---|
| No profile configured | Go to **2. Configuration guidance** |
| User says "用 Gemini 原生协议 / gemini native" | Use `--protocol gemini` (or a Gemini profile) |
| Any other image request | Use the OpenAI-compatible gateway — this is the default |
| User wants crop / inpaint / outpaint | Follow **5. Editing loop** |
| User wants to switch endpoint or default model | Follow **6. Profiles** |

To check configuration without exposing anything:

```bash
python SKILL_DIR/scripts/imagegen.py config list
```

If it reports no profiles, or `needs_setup: true`, enter configuration guidance proactively — do not ask the user for a key in chat.

## 2. Configuration guidance

Run one of these and let the user finish privately:

```bash
# Browser console, opened on 127.0.0.1 only (recommended)
python SKILL_DIR/scripts/imagegen.py serve-config

# Terminal wizard with hidden key input
python SKILL_DIR/scripts/setup_wizard.py
```

The flow in both: **protocol → endpoint URL → key → fetch models → choose default model → name the profile → done**. It supports multiple profiles and lets the user switch the active one and its default model.

When the console is running, open the printed URL in the preview panel so the user can interact with it directly. Do not read the key from any file or echo it.

Manual, non-interactive profile management is available for scripts; keys must come from stdin or an environment variable, never from a command-line argument:

```bash
python SKILL_DIR/scripts/config.py add --name my-gateway --protocol openai \
  --base-url https://api.openai.com/v1 --model gpt-image-2.5-sunburst --key-env IMAGE_API_KEY
```

## 3. Generate

```bash
python SKILL_DIR/scripts/imagegen.py generate \
  --prompt "雨夜窗台上的橘猫，赛博朋克风格" \
  --out ./imagegen-output
```

Useful flags:

- `--profile NAME` — use a specific configured endpoint
- `--protocol openai|gemini` — pick the first profile of that protocol (only use `gemini` when asked)
- `--model MODEL` — one-off model override
- `--size 1024x1024`, `--aspect 1:1` (Gemini), `--quality high`, `--n 2`
- `--image path.png` — reference / source image, repeatable
- `--mask mask.png` — inpaint; mask must be a PNG the same size as the source
- `--request-file file.uig-request.json` — continue an edit exported from the workbench
- `--out DIR` — output directory (default `./imagegen-output`)

The script prints one JSON line last. It contains `ok`, `protocol`, `model`, `images[].path`, `sha256`, and `studio`. Use those paths; do not parse any other stdout line.

Timeouts: image generation can take minutes. Give the command at least 180 seconds (360 for large/high-quality images) and do not kill it early.

## 4. Show the result in the conversation

The output directory contains:

- `image.png` — the **original upstream bytes**, written verbatim. No re-encode, no resize, no compression.
- `studio.html` — a self-contained preview and editing workbench with the image embedded.
- `preview.md` — a Markdown image link for agents that render Markdown previews.

Display rules:

- If a file-preview tool is available (for example `present_files`), present the PNG **and** `studio.html`. The PNG card lets the user open and save the original; the HTML opens the interactive workbench.
- Otherwise, output the Markdown image link from `preview.md` and give the absolute path to `studio.html` so the user can open it.
- Do not read the image back into context just to describe it. Report the path, model, and protocol briefly.

## 5. Editing loop (crop / inpaint / outpaint)

`studio.html` provides the mainstream quick tools:

- **裁剪** — drag a rectangle, export `crop.png`
- **画笔蒙版** — paint the region to regenerate, export `mask-openai.png` (transparent = repaint) or `mask-gemini.png` (white = repaint)
- **扩图** — set left/right/top/bottom padding, export `outpaint.png` plus its mask
- **下载原图** — downloads the exact original bytes, never a re-encoded copy

To continue an edit, the user exports `edit-request.uig-request.json` from the workbench and gives the agent its path:

```bash
python SKILL_DIR/scripts/imagegen.py generate \
  --request-file /path/to/edit-request.uig-request.json \
  --out ./imagegen-output
```

The script picks the correct mask convention for the active protocol automatically. The user's prompt is embedded in the request; `--prompt` overrides it.

If the user describes an edit in chat without a request file, use `--image` plus `--mask` and a clear prompt instead.

## 6. Profiles

```bash
imagegen.py config list                     # list all, with keys masked
imagegen.py config use NAME                 # switch active profile
imagegen.py config model NAME MODEL         # change that profile's default model
imagegen.py config show NAME                # details, key masked
imagegen.py config remove NAME              # delete a profile
```

The browser console also exposes switch / delete / save buttons, so the user can manage everything without the agent handling keys.

## 7. Protocol notes

- **OpenAI-compatible gateway (default)** — `GET {base}/models`, `POST {base}/images/generations`, `POST {base}/images/edits`. `base_url` must include its version path, e.g. `https://api.openai.com/v1`. PNG is requested and saved losslessly.
- **Gemini native (opt-in)** — `GET {base}/v1beta/models`, `POST {base}/v1beta/models/{model}:generateContent`; image bytes come back in `inlineData.data`. Default base is `https://generativelanguage.googleapis.com`.
- Details and gateway quirks: [references/protocols.md](references/protocols.md)
- Key storage and configuration details: [references/configuration.md](references/configuration.md)
- Editing and mask conventions: [references/editing.md](references/editing.md)
- Per-agent install commands (npx / scripts / manual): [references/installation.md](references/installation.md)

## 8. Per-agent invocation

The exact trigger syntax differs by agent (`/universal-image-gen` in Claude Code and DeepSeek Harness, `$universal-image-gen` in Codex CLI, `/skills list` in Gemini CLI, natural language everywhere). See `README.md` → "各主流 Agent 使用方式" for the full table and per-agent notes. This skill directory is installed into all mainstream agents' skills folders; the profile store in the user home directory is shared by all of them, so configuration only needs to be done once.

## 9. Verify the installation

```bash
python SKILL_DIR/scripts/selftest.py
```

It mocks both APIs and checks generation, byte fidelity, profile switching, and the editing loop. No real key or network needed.
