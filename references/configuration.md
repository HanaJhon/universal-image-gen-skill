# Configuration and key safety

## Where profiles live

Default: `~/.config/universal-image-gen/profiles.json` (Windows: under the user home directory). Override with `UNIVERSAL_IMAGE_GEN_CONFIG`.

Lookup order for the store: `--config-file PATH` > `UNIVERSAL_IMAGE_GEN_CONFIG` / `UIG_CONFIG_FILE` > the default path > an auto-discovered portable file (only when the default path does not exist — see **Route 2** below).

```json
{
  "version": 1,
  "active_profile": "openai-1",
  "profiles": {
    "openai-1": {
      "name": "openai-1",
      "protocol": "openai",
      "base_url": "https://api.openai.com/v1",
      "default_model": "gpt-image-2.5-sunburst",
      "models": ["..."],
      "secret": {"kind": "dpapi-v1", "value": "..."},
      "created_at": "...",
      "extra": {}
    }
  }
}
```

The `secret` reference never contains a usable plaintext key on Windows (DPAPI) or when the OS keyring is available. A `plain` kind means encryption was unavailable; re-run setup on a machine with keyring support.

## Why the key must not go through chat

A key typed into an agent conversation is stored in the transcript, the session log, and often the client's local database. An agent cannot reliably redact it after the fact. The only safe design is to keep it out of the conversation entirely:

1. `imagegen.py serve-config` starts an HTTP server bound to `127.0.0.1` with a random one-time token in the URL.
2. The agent opens that URL in the preview panel.
3. The user types the key into the browser page. It travels over loopback only, and the server encrypts it before writing the profile.
4. The agent sees only a masked summary from `config list`.

Fallback: `setup_wizard.py` uses `getpass` in a real terminal, so the key is never echoed or saved to shell history.

If a key is pasted in chat anyway, tell the user to revoke it. Do not try to "mask" it in a later message — the original message still exists.

## Console lifecycle

`serve-config` used to block until the user pressed Ctrl+C, which many agent UIs cannot send — the task then stayed "running" forever. It now exits on its own:

| Trigger | How |
|---|---|
| User clicks **完成配置** in the page | `POST /api/shutdown` → server exits with code 0 |
| `--exit-after-save N` | exits N seconds after a successful save (default off) |
| `--idle-timeout S` | exits after S seconds with no page activity (default 900, `0` disables) |

On exit it prints one JSON line with `closed`, `reason`, `config_path`, `active_profile`, and `profiles`, so the agent can confirm the result and end the task. If the requested port is already taken by a leftover console, it automatically binds a free port instead of failing.

Exiting the console **does not** affect saved configuration. The server is a stateless UI over `profiles.json` plus the encrypted secret store; `config use`, `config model`, `generate`, and `expand` read those files directly. Switching profiles after exit works exactly the same, and re-running `serve-config` simply reopens the UI.

## Hosted / web agents that cannot run local programs

Most hosted chat agents (web UIs and vendor sandboxes) cannot use either interactive path: there is no TTY for `setup_wizard.py`, and a server bound to `127.0.0.1` inside the vendor's sandbox is not reachable from the user's browser. Do not attempt `serve-config` there.

Pick by what the platform actually allows:

| Platform capability | Route | Key in transcript? |
|---|---|---|
| Secret / environment-variable settings | `UIG_*` env vars | no |
| Attachment upload, no env settings | portable config file + `--config-file` | no (key stays in the uploaded file) |
| Neither | unusable — use a local CLI agent | — |

### Route 1 — environment variables

Usually the platform's "secrets" or "environment" settings, so the key still never enters the chat:

| Variable | Required | Meaning |
|---|---|---|
| `UIG_API_KEY` | yes | API key |
| `UIG_BASE_URL` | no | endpoint, default `https://api.openai.com/v1` (or the Gemini default) |
| `UIG_PROTOCOL` | no | `openai` (default) or `gemini` |
| `UIG_MODEL` | no | default model |
| `UIG_PROFILE` | no | display name, default `env-<protocol>` |

Behaviour:

- Saved profiles always win. Env vars are only used when nothing is saved, or when the user passes `--profile env`.
- An env profile is in-memory only: nothing is written to disk, and generated results report `"profile_source": "env"`.
- `config env` prints the current env status with the key masked. `generate` on an unconfigured setup returns `env_fallback.current` so the agent can tell the user exactly which variable is missing.

### Route 2 — portable config file

For sandboxes where the user can upload a file but cannot change env vars or edit anything inside the skill. The skill reads the file, so no file editing is required on the user's side.

**Producing the file** (on a machine that is already configured):

```bash
python scripts/imagegen.py config export --with-key --out imagegen-config.json
```

The key is written to the file only. The printed summary contains `path`, `profiles`, `contains_keys`, and `usage` — never the key — so running this inside a chat does not expose it.

**Shape.** Either the full exported store, or a single flat profile:

```json
{
  "api_key": "sk-...",           // or "key_env": "MY_KEY" to reference a variable
  "base_url": "https://api.openai.com/v1",
  "protocol": "openai",
  "model": "nano-banana-pro"
}
```

`profiles` may be an object (named profiles) or an array. Field aliases accepted: `key`/`token` for `api_key`, `base` for `base_url`, `model` for `default_model`.

**Using it.**

```bash
python scripts/imagegen.py generate --prompt "..." --config-file /mnt/data/imagegen-config.json
python scripts/imagegen.py config list --config-file /mnt/data/imagegen-config.json
```

- `--config-file` is accepted by every subcommand; it is stripped before argument parsing, so it can go before or after the subcommand.
- Equivalent environment variable: `UIG_CONFIG_FILE`.
- **Auto-discovery** applies when the default store does not exist: the skill looks for `imagegen-config.json`, `uig-config.json`, or `universal-image-gen.json` in `UIG_CONFIG_DIRS`, `UIG_UPLOAD_DIR`, the working directory, `/mnt/data`, `/mnt/user-data/uploads`, `/home/oai/share`, `/content`, `/tmp/uploads`, `~/Downloads`, `~/Desktop`, `~/Documents`, and the skill directory itself. Nothing is created or modified by discovery.
- Discovery / explicit use is read-only: it never overwrites `profiles.json`. Reports show `"profile_source": "portable"` and `config list` shows `"config_source": "portable"`.

### Read-only stores

Upload mounts are usually read-only. Reading a profile, generating, editing, and expanding all work. Commands that persist state (`config use`, `config model`, `config add`, `config remove`) either write back to the portable file when it is writable, or fail with guidance:

1. copy the file to a writable path and pass `--config-file /writable/imagegen-config.json`;
2. use env vars instead (nothing is persisted);
3. stay read-only and use `--profile NAME` / `--model MODEL` for one-off overrides, which never write.

`active_profile` resolution falls back in memory when the store is unwritable, so a config without `active_profile` still works.

### Merging back

```bash
python scripts/imagegen.py config import imagegen-config.json
```

Profiles are merged into the local store, duplicate names get a `-2`/`-3` suffix, and plaintext keys are re-encrypted with DPAPI / the OS keyring.

Note that a hosted agent also needs a filesystem to receive `image.png`. If the platform cannot run Python or return files, the skill cannot work there at all — use a local CLI agent instead.

## Multiple profiles and switching

- Add as many profiles as needed, of both protocols.
- `config use NAME` changes the active profile.
- `config model NAME MODEL` changes one profile's default model without touching others.
- `generate --protocol gemini` selects a Gemini profile even when OpenAI is active, without changing the active profile.
- `generate --profile NAME --model MODEL` is a one-off override; nothing is persisted.

## Optional `extra` fields

| Field | Meaning |
|---|---|
| `auth_header`, `auth_prefix` | OpenAI gateway auth header override |
| `force_b64_json` | Send `response_format: b64_json` even for GPT Image models |
| `edit_image_field`, `edit_mask_field` | Multipart field names for unusual gateways |
| `auth_mode: "query"` | Gemini key in `?key=` instead of a header |
| `response_modalities` | Gemini `generationConfig.responseModalities` override |
