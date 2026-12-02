# Configuration and key safety

## Where profiles live

Default: `~/.config/universal-image-gen/profiles.json` (Windows: under the user home directory). Override with `UNIVERSAL_IMAGE_GEN_CONFIG`.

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

Use environment variables instead — usually the platform's "secrets" or "environment" settings, so the key still never enters the chat:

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
