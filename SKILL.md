---
name: universal-image-gen
display_name: 通用生图
display_name_en: Universal Image Gen
description: "Generate and edit images through OpenAI-compatible gateways or Gemini native API, with untouched original PNG output shown as an in-conversation preview and official size/aspect-ratio presets auto-matched to the selected GPT or Nano Banana model. Use whenever the user asks to 生图/画图/出图/生成图片/文生图/图生图/局部重绘/扩图/扩展图片, mentions image generation models (gpt-image, nano-banana, gemini-image, DALL-E, flux), asks for 4K/分辨率/尺寸/比例, wants to switch image API endpoints or default models, or needs to configure image-generation API keys. Default protocol is the OpenAI-compatible gateway; switch to Gemini native only when the user explicitly asks for it."
description_zh: 跨 Agent 生图技能：默认走 OpenAI 兼容网关，按需切 Gemini 原生协议；原图字节不重编码，对话内预览原图，并按所选模型自动匹配官方尺寸与比例。
description_en: Cross-agent image generation skill. OpenAI-compatible gateway by default, Gemini native on demand; original bytes preserved, previewed in-conversation, with official size and aspect-ratio presets matched to the selected model.
version: 1.7.1
author: Lochou
license: MIT
compatibility: "Python 3.10+. Pillow is required only for the `expand` command (pip install Pillow). Needs network access to the configured image API."
examples_zh:
  - "用 nano-banana-pro 画一张雨夜窗台的橘猫，4K、1:1"
  - "把这张图扩成 4:5 竖版，原图比例保留"
  - "帮我配置生图接口，然后切到另一套网关"
examples_en:
  - "Draw a cat on a rainy windowsill with nano-banana-pro at 4K, 1:1"
  - "Outpaint this image to a 4:5 portrait, keeping the subject"
  - "Configure an image API endpoint, then switch to another gateway"
metadata:
  author: Lochou
  version: "1.7.1"
  protocol_default: openai
---

# Universal Image Gen

One skill, two protocols, original bytes preserved, preview inside the conversation.

`SKILL_DIR` below means the directory containing this `SKILL.md`. Some agents substitute `{baseDir}`; if yours does not, resolve the path yourself and use absolute paths in every command.

## 0. Read this first — key safety

**Do not ask for an API key in chat by default.** Anything typed into a chat becomes part of the transcript, and agents cannot reliably redact it afterwards. Instead:

- Preferred: start the localhost console — `python SKILL_DIR/scripts/imagegen.py serve-config` — and open the URL it prints in the preview panel. The user types the key into that browser page. It never reaches the conversation.
- Alternative: `python SKILL_DIR/scripts/setup_wizard.py` in a real terminal. The key is entered with hidden input.
- Hosted/web agents: first check whether the platform already injected a key (`config env` → `platform_env`). If not, use the one-line paste or uploaded-file routes in **2. Configuration guidance**.
- **Only exception for chat-pasted keys**: the platform has no secret store and the user finds file uploads cumbersome. Then use Route 2 in section 2 — one line, piped to `config paste`, never echoed back — and disclose once that the line stays in the history, so a spend-limited/rotated key is preferable.
- If the user *already* pasted a key into the chat, tell them plainly: that key is exposed in the transcript and should be revoked/rotated at the provider. Then configure it through one of the safe paths above. Do not repeat the key back.

Keys are stored with Windows DPAPI or the OS keyring when available; the agent only ever sees a masked summary.

## 1. Decide what to do

| Situation | Action |
|---|---|
| No profile configured | Go to **2. Configuration guidance** |
| User says "用 Gemini 原生协议 / gemini native" | Use `--protocol gemini` (or a Gemini profile) |
| Any other image request | Use the OpenAI-compatible gateway — this is the default |
| User asks for a size, ratio, or resolution | Follow **3. Generate → Automatic size and aspect ratio** |
| User wants to edit an existing image | Follow **5. Editing an image** |
| User wants to expand / outpaint an image | Follow **5b. Expanding an image** |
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

**The console ends itself.** The user clicks **完成配置** in the page, or pass `--exit-after-save N` to exit N seconds after saving; `--idle-timeout S` (default 900, `0` disables) is a safety net. On exit it prints one JSON line with `closed`, `reason`, `config_path`, `active_profile`, and `profiles` — read that line, then end the task instead of leaving a server running. If the port is busy it picks a free one automatically.

Exiting does not touch the saved configuration: profiles live in `profiles.json` plus the encrypted secret store, and `config use` / `config model` / `generate` keep working afterwards. Do not warn the user that stopping the console loses their setup — it does not.

### Hosted agents that cannot start local programs

If the agent has no real terminal and the user's browser cannot reach the sandbox's `127.0.0.1`, neither interactive path works. Try these in order — stop at the first that applies:

| # | Situation | Effort for the user |
|---|---|---|
| 1 | The platform already injected `OPENAI_API_KEY` / `GEMINI_API_KEY` | zero — just generate |
| 2 | No usable key injected, but the user has one | one chat message (`url \| key \| model`) |
| 3 | User cares about the key never appearing in the transcript | upload one small file, or set `UIG_*` secrets |
| 4 | Nothing above | the skill cannot run there; suggest a local CLI agent |

**Route 1 — zero config.** Run `config env` first. If `platform_env.available` is true, or a generate call returns `profile_source: "platform-env"`, the platform's own gateway is already in use — do not ask the user for anything. Override with `--profile platform` / `UIG_*` / a pasted config when the injected key has no image model.

**Route 2 — one-line paste (no upload).** Default for hosted agents:

1. Ask for one line in the chat, formatted as `接口地址 | 密钥 | 模型` (a bare key alone rotates the current profile; a `config share` code also works). Say it once, briefly: this line stays in the conversation history, so a spend-limited key that gets rotated afterwards is the safer choice.
2. Pipe it straight into the skill — never retype the key into a command argument:

```bash
printf '%s' 'https://api.example.com/v1 | sk-xxxx | nano-banana-pro' \
  | python SKILL_DIR/scripts/imagegen.py config paste
```

3. The JSON result reports `profiles`, `active_profile`, masked `key`, and `warnings` — **never** the key. Do not repeat the key in your reply. Then continue with normal `generate` calls; the pasted store is picked up automatically next turn.

If the user already configured this skill somewhere else, `python SKILL_DIR/scripts/imagegen.py config share` in a local terminal prints one `uig1:...` line (about 200 characters) that can be pasted instead — same one message, no file, all profiles intact. Run through an agent instead of a terminal, it deliberately writes `imagegen-share.txt` and returns only the path, so the key never lands in the chat window; tell the user to open that file locally and send its content.

`config paste` writes to the first writable location: the normal store, then `$UIG_UPLOAD_DIR`, `/mnt/data`, `/mnt/user-data/outputs`, the working directory. A read-only sandbox home is not a problem. Re-pasting a different key for the same endpoint updates that profile in place instead of piling up new ones.

**Route 3 — key never in the transcript.** Either platform secrets:

| Variable | Required | Meaning |
|---|---|---|
| `UIG_API_KEY` | yes | API key |
| `UIG_BASE_URL` | no | endpoint, default `https://api.openai.com/v1` |
| `UIG_PROTOCOL` | no | `openai` (default) or `gemini` |
| `UIG_MODEL` | no | default model |

…or an uploaded file: `config export --with-key --out imagegen-config.json` on a configured machine (key goes into the file only, stdout shows just the path), upload it, then add `--config-file <uploaded path>` to commands:

```bash
python SKILL_DIR/scripts/imagegen.py generate --prompt "..." \
  --config-file /mnt/data/imagegen-config.json
```

Saved profiles always win over env vars; use `--profile env` to force the `UIG_*` profile for one run. Nothing is written to disk in env mode, and the report shows `"profile_source": "env"`.

Details for both options:

- `--config-file` works on every subcommand (`generate`, `expand`, `config`, `serve-config`), before or after the subcommand.
- Without it, the skill auto-discovers `imagegen-config.json` / `uig-config.json` in the working directory and the usual upload dirs (`/mnt/data`, `/mnt/user-data/uploads`, `~/Downloads`, the skill dir …). Setting `UIG_CONFIG_DIRS` narrows the search.
- The file may be a single flat profile (`api_key`, `base_url`, `protocol`, `model`) or a full exported store with several profiles; select one with `--profile NAME`.
- Upload mounts are read-only: reading, generating, editing and expanding all work. `config use` / `config model` may fail — use `--profile` / `--model` for one-off overrides instead, they never write.
- Back on a normal machine, merge it in with `config import imagegen-config.json` (keys are re-encrypted).
- If the user has no configured machine to export from, they can hand-write the four-field JSON above and upload it.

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
- `--size 1024x1024|4K|auto` — explicit size or resolution tier; leave empty for automatic matching
- `--aspect 16:9` — explicit aspect ratio (Gemini uses `imageConfig.aspectRatio`)
- `--quality high`, `--n 2` — rendering options
- `--image path.png` — reference / source image, repeatable
- `--mask mask.png` — inpaint; same size as the source (OpenAI: transparent area; Gemini: white area = repaint region)
- `--out DIR` — output directory (default `./imagegen-output`)
- `--config-file PATH` — read profiles from a specific file, e.g. one the user uploaded (hosted agents; see **2. Configuration guidance**)

The script prints one JSON line last. It contains `ok`, `protocol`, `model`, `layout`, `images[].path`, `sha256`, and `preview_md`. Use those paths; do not parse any other stdout line.

Timeouts: image generation can take minutes. Give the command at least 180 seconds (360 for large/high-quality images) and do not kill it early.

### Automatic size and aspect ratio

The selected **model's** official preset is applied automatically — presets are keyed by model name, **never by protocol**. A nano-banana model is 1:1 + 4K on a grsai OpenAI-compatible profile just as it is on Gemini native. Priority: **explicit `--size` / `--aspect` > reference image > default**.

- No explicit value and no reference image: **1:1 + 4K**. Pixel-style models (GPT) resolve to `2880x2880` (largest square under the official 8,294,400-pixel / 3840-edge cap); tier-style models (Nano Banana) use `aspectRatio: 1:1` + `imageSize: 4K` = 4096x4096.
- No explicit value but an `--image` reference: read its pixel dimensions and pick the **nearest official ratio**; keep the 4K tier. Exact official sizes are preferred when they match.
- Unsupported values are snapped to the nearest official preset and explained in `layout.notes`. Models without 4K support (e.g. `gemini-3.1-flash-lite-image`) fall back to their highest supported size.
- Do not guess model capabilities. See [references/model-presets.md](references/model-presets.md) for the full official model/ratio/resolution tables and source links.

**grsai gateway quirk:** grsai's OpenAI-compatible endpoint silently ignores size params on nano-banana models and returns ~1024x1024. When a profile uses a grsai base URL with a `nano-banana*` model, the skill automatically routes to grsai's native async task API so 4K actually applies. The saved profile is unchanged; the report shows `protocol: grsai`, `configured_protocol: openai`, `routed: true`. GPT models and other gateways are unaffected.

## 4. Show the result in the conversation

The output directory contains:

- `image.png` — the **original upstream bytes**, written verbatim. No re-encode, no resize, no compression.
- `preview.md` — a Markdown image link for agents that render Markdown previews.

Display rules:

- If a file-preview tool is available (for example `present_files`), present the PNG so the user can open and save the original. `preview.md` is a fallback for agents that render Markdown images.
- Otherwise, output the Markdown image link from `preview.md` and give the absolute path to the PNG.
- Do not read the image back into context just to describe it. Report the path, model, and protocol briefly.

## 5. Editing an image

There is no built-in editor. When the user wants to change an existing image, ask for (or generate) a source image and a mask, then call the backend directly:

```bash
python SKILL_DIR/scripts/imagegen.py generate \
  --image /path/to/source.png \
  --mask /path/to/mask.png \
  --prompt "把白色区域改成玻璃温室，保留原有光影" \
  --out ./imagegen-output
```

Mask conventions:

- **OpenAI-compatible gateway**: transparent area of the mask is repainted; opaque area is preserved.
- **Gemini native**: white area of a white-on-black mask is repainted (sent as an extra image plus a text instruction).

The mask should match the source image's pixel dimensions. See [references/editing.md](references/editing.md) for details.

## 5b. Expanding an image (outpaint)

Use the dedicated `expand` command — it guarantees the result lands on an **official model size**:

```bash
python SKILL_DIR/scripts/imagegen.py expand \
  --image /path/to/source.png \
  --aspect 16:9 --size 4K --pad 0.15 \
  --prompt "向四周自然扩展场景" \
  --out ./imagegen-output
```

- `--aspect` — target ratio; leave empty to use the source image's nearest official ratio.
- `--size` — resolution tier; leave empty for 4K. The target canvas is computed from the selected **model's** official preset.
- `--pad` — repaint band per edge as a fraction of the canvas (default `0.15`, i.e. 15%; `0.2` = 20%). Must be between 0 and 0.5.

Sizing rule (do not reimplement it yourself):

1. Compute the official canvas from the model preset (e.g. nano-banana-pro 16:9 + 4K → 4096x2304).
2. If the source is **larger** than that canvas, scale it down proportionally so it fits inside the canvas **with the padding band still reserved**, then center it. Example: 4096x4096 → 16:9 4K becomes ~1614x1614 placed in a 4096x2304 canvas.
3. If the source already fits, keep its native size and center it.
4. Generate a protocol-correct mask: OpenAI gets a transparent band (repaint region), Gemini / grsai get a white-on-black band.
5. Send the canvas + mask through `backend.edit`; the returned bytes are saved verbatim.

The JSON report adds an `outpaint` object with `original_size`, `canvas_size`, `placed_size`, `offset`, `scale`, `downscaled`, and `mask_convention`, so the actual geometry can be verified. Requires Pillow (`pip install Pillow`).

## 6. Profiles

```bash
imagegen.py config list                     # list all, with keys masked
imagegen.py config use NAME                 # switch active profile
imagegen.py config model NAME MODEL         # change that profile's default model
imagegen.py config show NAME                # details, key masked
imagegen.py config remove NAME              # delete a profile
imagegen.py config share                    # print a uig1:... line to send to a hosted agent
imagegen.py config paste                    # read that line (stdin) and configure
imagegen.py config export --with-key --out imagegen-config.json   # portable file for hosted agents
imagegen.py config import imagegen-config.json                    # merge a portable file back
```

Every `config` command also accepts `--config-file PATH`, so a read-only uploaded store can be inspected without touching the local one.

The browser console also exposes switch / delete / save buttons, so the user can manage everything without the agent handling keys.

## 7. Protocol notes

- **OpenAI-compatible gateway (default)** — `GET {base}/models`, `POST {base}/images/generations`, `POST {base}/images/edits`. `base_url` must include its version path, e.g. `https://api.openai.com/v1`. PNG is requested and saved losslessly.
- **Gemini native (opt-in)** — `GET {base}/v1beta/models`, `POST {base}/v1beta/models/{model}:generateContent`; image bytes come back in `inlineData.data`. Default base is `https://generativelanguage.googleapis.com`.
- Details and gateway quirks: [references/protocols.md](references/protocols.md)
- Key storage and configuration details: [references/configuration.md](references/configuration.md)
- Editing, masks, and outpaint geometry: [references/editing.md](references/editing.md)
- Official size / ratio / resolution presets: [references/model-presets.md](references/model-presets.md)
- Per-agent install commands (npx / scripts / manual): [references/installation.md](references/installation.md)

## 8. Per-agent invocation

The exact trigger syntax differs by agent (`/universal-image-gen` in Claude Code and DeepSeek Harness, `$universal-image-gen` in Codex CLI, `/skills list` in Gemini CLI, natural language everywhere). See `README.md` → "各主流 Agent 使用方式" for the full table and per-agent notes. This skill directory is installed into all mainstream agents' skills folders; the profile store in the user home directory is shared by all of them, so configuration only needs to be done once.

## 9. Verify the installation

```bash
python SKILL_DIR/scripts/selftest.py
```

It mocks both APIs and checks generation, byte fidelity, profile switching, official preset matching, CLI image editing, outpaint geometry, console lifecycle, portable/one-line configuration, and platform-key detection. No real key or network needed.
