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
