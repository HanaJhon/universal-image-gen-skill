"""One-line configuration: share a code, paste it into the chat, done.

Uploading a file is the safe way to hand a key to a hosted agent, but it is
clumsy. This module adds the low-friction alternative the user asked for:

  local terminal:  imagegen.py config share          ->  uig1:eyJ2IjoxLCJwIjo...
  chat message:    "uig1:eyJ2IjoxLCJwIjo..."         ->  agent pipes it to config paste

`paste` also accepts a plain one-liner (``url | key | model``), a JSON object,
or just a bare key to rotate the active profile. It writes to the first
writable store, so a read-only sandbox home still works, and it never echoes
the key back.

Trade-off, stated once and honestly: a pasted key lives in the transcript.
`share`/`paste` exist for platforms with no secret store and no patience for
file uploads; the environment-variable and uploaded-file routes remain the
safer options.
"""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path

import secret_store
from common import config_path, load_config, now_iso, profile_key_summary

PREFIX = "uig1:"

_URL_RE = re.compile(r"https?://[^\s|,;，；、'\"]+")
_LABEL_URL_RE = re.compile(r"(?:base[_\s-]?url|endpoint|接口|地址|链接)\s*[:=：]\s*([^\s，；、,;]+)", re.I)
_LABEL_KEY_RE = re.compile(r"(?:api[_\s-]?key|apikey|key|token|密钥|令牌)\s*[:=：]\s*([A-Za-z0-9_\-.~+/=]{8,})", re.I)
_LABEL_MODEL_RE = re.compile(r"(?:default[_\s-]?model|model|模型)\s*[:=：]\s*([A-Za-z0-9_.\-]+)", re.I)
_SK_RE = re.compile(r"\b(sk-[A-Za-z0-9_\-]{6,}|AIza[0-9A-Za-z_\-]{10,}|[A-Za-z0-9]{32,})\b")
_MODEL_RE = re.compile(
    r"\b((?:gpt-image|nano-banana|gemini|imagen|dall-e|flux|seedream|qwen-image)"
    r"[A-Za-z0-9_.\-]*)", re.I)


class PasteError(ValueError):
    pass


# --------------------------------------------------------------------------- #
# parsing
# --------------------------------------------------------------------------- #

def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _infer_protocol(base_url: str, model: str, text: str) -> str:
    haystack = f"{base_url} {model}".lower()
    if "generativelanguage" in haystack or "aiplatform" in haystack:
        return "gemini"
    if re.search(r"(原生|native)\s*(gemini|协议)", text, re.I):
        return "gemini"
    return "openai"


def _clean_base(value: str) -> str:
    return value.strip().strip(").,;，；、'\"").rstrip("/")


def _from_code(text: str) -> list[dict] | None:
    match = re.search(PREFIX + r"([A-Za-z0-9_\-\+/=]+)", text)
    if not match:
        return None
    try:
        payload = json.loads(_b64decode(match.group(1)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PasteError(f"配置码无法解析：{exc}") from exc
    items = payload.get("p") or payload.get("profiles") or []
    if isinstance(items, dict):
        items = list(items.values())
    if not isinstance(items, list) or not items:
        raise PasteError("配置码里没有配置项")
    return items


def _from_json(text: str) -> list[dict] | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise PasteError(f"JSON 无法解析：{exc}") from exc
    import portable
    store = portable.normalise(data, Path("<pasted>"))
    out = []
    for profile in store["profiles"].values():
        ref = profile.get("secret") or {}
        out.append({
            "name": profile["name"],
            "protocol": profile["protocol"],
            "base_url": profile["base_url"],
            "model": profile["default_model"],
            "api_key": ref.get("value") if ref.get("kind") == "plain" else "",
            "key_env": ref.get("name") if ref.get("kind") == "env" else "",
        })
    return out


def _from_plain(text: str) -> list[dict]:
    """Best-effort parse of `url | key | model`, labelled text, or a bare key."""
    base = ""
    key = ""
    model = ""
    name = ""

    labelled_url = _LABEL_URL_RE.search(text)
    labelled_key = _LABEL_KEY_RE.search(text)
    labelled_model = _LABEL_MODEL_RE.search(text)
    if labelled_url:
        base = _clean_base(labelled_url.group(1))
    if labelled_key:
        key = labelled_key.group(1)
    if labelled_model:
        model = labelled_model.group(1)
    key_env = ""
    env_match = re.search(r"(?:key[_\s-]?env|密钥变量)\s*[:=：]\s*([A-Z_][A-Z0-9_]*)",
                          text, re.I)
    if env_match:
        key_env = env_match.group(1)

    if not base:
        found = _URL_RE.search(text)
        if found:
            base = _clean_base(found.group(0))
    scan = text
    if base:
        # A long path segment inside the URL must not be mistaken for a key.
        for url in _URL_RE.findall(text):
            scan = scan.replace(url, " ")
    if not key:
        for candidate in _SK_RE.findall(scan):
            if candidate.lower() == model.lower():
                continue
            key = candidate
            break
    if not model:
        for part in re.split(r"[|\n,;，；]", scan):
            found = _MODEL_RE.search(part)
            if found:
                model = found.group(1)
                break
    name_match = re.search(r"(?:name|配置名|名字)\s*[:=：]\s*([\w.\-]+)", text, re.I)
    if name_match:
        name = name_match.group(1)

    if not (base or key or model or key_env):
        raise PasteError("没有识别到接口地址 / 密钥 / 模型中的任何一项")
    return [{
        "name": name,
        "protocol": _infer_protocol(base, model, text),
        "base_url": base,
        "model": model,
        "api_key": key,
        "key_env": key_env,
    }]


def parse(text: str) -> list[dict]:
    """Parse any accepted paste format into a list of profile dicts."""
    text = (text or "").strip().strip("`")
    if not text:
        raise PasteError("没有从标准输入读到内容")
    for parser in (_from_code, _from_json):
        items = parser(text)
        if items:
            return items
    return _from_plain(text)


# --------------------------------------------------------------------------- #
# writing
# --------------------------------------------------------------------------- #

def _store_targets(explicit: str | None) -> list[Path]:
    if explicit:
        return [Path(explicit).expanduser().resolve()]
    candidates = [config_path()]
    for entry in (os.environ.get("UIG_UPLOAD_DIR"), "/mnt/data",
                  "/mnt/user-data/outputs", str(Path.cwd())):
        if entry:
            candidates.append(Path(entry) / "imagegen-config.json")
    unique: list[Path] = []
    for path in candidates:
        if path not in unique:
            unique.append(path)
    return unique


def _read_store(path: Path) -> dict:
    if not path.exists():
        return {"version": 1, "active_profile": None, "profiles": {}}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw.get("profiles"), dict):
        import portable
        raw = portable.normalise(raw, path)
    raw.setdefault("version", 1)
    raw.setdefault("profiles", {})
    return raw


def _unique_name(profiles: dict, wanted: str, base_url: str) -> str:
    if wanted:
        return wanted
    for existing in profiles.values():
        if (existing.get("base_url") or "").rstrip("/") == base_url.rstrip("/"):
            return existing.get("name") or ""
    i = 1
    while f"chat-{i}" in profiles:
        i += 1
    return f"chat-{i}"


def _apply(cfg: dict, items: list[dict], *, name: str | None,
           model: str | None, protocol: str | None) -> tuple[list[str], bool]:
    profiles = cfg["profiles"]
    active = cfg.get("active_profile")
    active_profile = profiles.get(active) if active else None
    touched: list[str] = []
    created_any = False

    for item in items:
        base_url = _clean_base(item.get("base_url") or "")
        target_model = (model or item.get("model") or "").strip()
        target_key = (item.get("api_key") or "").strip()
        key_env = (item.get("key_env") or "").strip()

        if not base_url and not target_key and not key_env:
            continue
        if not base_url and active_profile:
            # Bare key / bare model: rotate or retarget the active profile.
            base_url = active_profile.get("base_url") or ""
            target_model = target_model or active_profile.get("default_model") or ""

        chosen = _unique_name(profiles, name or item.get("name") or "", base_url)
        if not chosen:
            raise PasteError("无法确定配置名")
        existing = profiles.get(chosen) or {}
        proto = protocol or item.get("protocol") or existing.get("protocol") or "openai"

        if key_env:
            secret = {"kind": "env", "name": key_env}
        elif target_key:
            secret = secret_store.put_secret(chosen, target_key)
        else:
            secret = existing.get("secret") or {}

        if chosen not in profiles:
            created_any = True
        profiles[chosen] = {
            "name": chosen,
            "protocol": proto,
            "base_url": base_url or existing.get("base_url") or "",
            "default_model": target_model or existing.get("default_model") or "",
            "models": existing.get("models") or [],
            "secret": secret,
            "created_at": existing.get("created_at") or now_iso(),
            "extra": existing.get("extra") or {},
            "source": "file" if not key_env else existing.get("source", "file"),
        }
        if chosen not in touched:
            touched.append(chosen)

    if not touched:
        raise PasteError("粘贴内容里没有可用的接口地址或密钥")
    cfg["active_profile"] = touched[0]
    return touched, created_any


def ingest(text: str, *, name: str | None = None, model: str | None = None,
           protocol: str | None = None, target: str | None = None) -> dict:
    items = parse(text)
    errors: list[str] = []
    for path in _store_targets(target):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            cfg = _read_store(path)
            touched, created = _apply(cfg, items, name=name, model=model,
                                      protocol=protocol)
            path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                            encoding="utf-8")
            try:
                path.chmod(0o600)
            except OSError:
                pass
        except (OSError, PermissionError) as exc:
            errors.append(f"{path}: {exc}")
            continue

        profile = cfg["profiles"][touched[0]]
        warnings: list[str] = []
        if (profile.get("secret") or {}).get("kind") == "plain":
            warnings.append("该环境没有可用的加密存储，密钥以明文保存在配置文件中"
                            "（沙箱销毁即失效；本地机器建议重新配置以启用 DPAPI/钥匙串）")
        if len(items) > 1:
            warnings.append(f"本次写入 {len(touched)} 个配置：{', '.join(touched)}")
        return {
            "ok": True,
            "store": str(path),
            "created": created,
            "profiles": touched,
            "active_profile": cfg["active_profile"],
            "profile": {
                "name": profile["name"],
                "protocol": profile["protocol"],
                "base_url": profile["base_url"],
                "default_model": profile["default_model"],
                "key": profile_key_summary(profile),
            },
            "warnings": warnings,
        }
    raise PasteError(
        "没有可写的配置位置。请用 --config-file 指定一个可写路径，"
        "或改用环境变量 UIG_API_KEY。详情：" + "；".join(errors))


# --------------------------------------------------------------------------- #
# sharing
# --------------------------------------------------------------------------- #

def share(names: list[str] | None = None, include_all: bool = False) -> dict:
    import secret_store

    cfg = load_config()
    if not cfg["profiles"]:
        raise ValueError("当前没有配置可分享，请先完成配置")
    if include_all:
        selected = list(cfg["profiles"])
    elif names:
        missing = [n for n in names if n not in cfg["profiles"]]
        if missing:
            raise ValueError(f"找不到配置：{', '.join(missing)}")
        selected = names
    else:
        active = cfg.get("active_profile")
        if active not in cfg["profiles"]:
            raise ValueError("没有当前配置，请用 --profile 指定或先 config use")
        selected = [active]

    payload: list[dict] = []
    for name in selected:
        profile = cfg["profiles"][name]
        key = secret_store.get_secret(profile) or ""
        item = {
            "name": profile.get("name") or name,
            "protocol": profile.get("protocol"),
            "base_url": profile.get("base_url"),
            "model": profile.get("default_model"),
            "api_key": key,
        }
        ref = profile.get("secret") or {}
        if not key and ref.get("kind") == "env":
            item["key_env"] = ref.get("name")
        if not key and not item.get("key_env"):
            raise ValueError(f"配置 {name!r} 的密钥不可用，无法生成配置码")
        payload.append(item)

    code = PREFIX + _b64encode(json.dumps({"v": 1, "p": payload},
                                          ensure_ascii=False,
                                          separators=(",", ":")).encode("utf-8"))
    return {
        "ok": True,
        "code": code,
        "profiles": selected,
        "contains_keys": any(item.get("api_key") for item in payload),
        "usage": "把上面这行 code 整段发给在线 Agent，让它执行："
                 "printf '%s' '<code>' | python <skill>/scripts/imagegen.py config paste",
        "warning": "配置码里含明文密钥。请在终端里执行本命令，不要把界面切到 Agent 窗口后再复制；"
                   "粘贴进对话后该消息会留在记录里，建议使用限额密钥并在会话结束后轮换。",
    }
