"""Grsai native async task protocol (/v1/api/generate + /v1/api/result).

Why this backend exists:
  grsai's OpenAI-compatible /images/generations endpoint silently ignores the
  `size`/`imageSize`/`aspectRatio` params for nano-banana models and returns
  arbitrary ~1K images. Its native task API honours `imageSize: "4K"` and
  `aspectRatio: "1:1"`, producing true 4096x4096 output.

The skill routes to this backend automatically when a profile's base_url is a
grsai node and the model is a nano-banana model. Users keep their existing
OpenAI-protocol profile; no reconfiguration is needed.
"""
from __future__ import annotations

import base64
import json
import time
import urllib.parse
from typing import Any

import http_util
from common import detect_mime
from backends.base import BaseBackend, GeneratedImage

DOMESTIC = "https://grsai.dakka.com.cn"
GLOBAL = "https://grsaiapi.com"
GRSAI_HOSTS = ("grsai.dakka.com.cn", "grsaiapi.com", "grsai.ai")


def is_grsai_url(url: str) -> bool:
    value = (url or "").lower()
    return any(host in value for host in GRSAI_HOSTS)


def is_nano_model(model: str) -> bool:
    return (model or "").strip().lower().startswith("nano-banana")


class GrsaiNativeBackend(BaseBackend):
    protocol = "grsai"

    @staticmethod
    def _root(profile: dict[str, Any]) -> str:
        base = (profile.get("base_url") or "").strip().rstrip("/")
        if not base:
            raise RuntimeError("该配置缺少接口链接（base_url）")
        # Accept both https://host/v1 and https://host as config values.
        if base.endswith("/v1"):
            base = base[:-3]
        return base

    @staticmethod
    def _nodes(profile: dict[str, Any]) -> list[str]:
        """Return preferred node first, then the other official node for failover."""
        root = GrsaiNativeBackend._root(profile)
        preferred = GLOBAL if "grsaiapi.com" in root else DOMESTIC
        other = DOMESTIC if preferred == GLOBAL else GLOBAL
        return [preferred, other] if root in (preferred, preferred + "/v1") else [root, other]

    def _headers(self, key: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "universal-image-gen-skill/1.0",
        }

    @staticmethod
    def _retry(fn, *, tries: int = 3):
        """Retry transient network failures (grsai nodes intermittently drop TLS)."""
        last: Exception | None = None
        for attempt in range(max(1, tries)):
            try:
                return fn()
            except RuntimeError as exc:
                last = exc
                text = str(exc).lower()
                transient = ("ssl", "eof", "网络请求失败", "下载失败", "timeout",
                             " 429", " 500", " 502", " 503")
                if attempt + 1 < tries and any(m in text for m in transient):
                    time.sleep(1 + attempt)
                    continue
                raise
        raise last  # pragma: no cover

    def list_models(self, profile: dict[str, Any], key: str) -> list[str]:
        # grsai native API has no models endpoint; reuse the OpenAI surface.
        url = self._root(profile) + "/v1/models"
        data = self._retry(lambda: http_util.request_json(url, headers=self._headers(key),
                                                          timeout=60))
        ids = []
        for item in data.get("data", []) or []:
            mid = item.get("id") if isinstance(item, dict) else str(item)
            if mid:
                ids.append(str(mid))
        return sorted(set(ids))

    def _data_uri(self, raw: bytes) -> str:
        return f"data:{detect_mime(raw)};base64,{base64.b64encode(raw).decode('ascii')}"

    def _submit_and_wait(self, root: str, key: str, body: dict[str, Any],
                         timeout: int, poll_interval: float) -> list[str]:
        headers = self._headers(key)
        payload = self._retry(lambda: http_util.request_json(
            root + "/v1/api/generate", method="POST", headers=headers,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            timeout=min(120, timeout)), tries=4)
        urls: list[str] = []
        for item in payload.get("results", []) or []:
            if isinstance(item, dict) and item.get("url"):
                urls.append(str(item["url"]))
        if urls:
            return urls
        job_id = payload.get("id")
        if not job_id:
            raise RuntimeError(f"grsai 未返回任务 id：{str(payload)[:200]}")
        deadline = time.time() + max(60, timeout)
        result_url = root + "/v1/api/result?id=" + urllib.parse.quote(str(job_id))
        while time.time() < deadline:
            try:
                result = self._retry(lambda: http_util.request_json(
                    result_url, headers=headers, timeout=30), tries=4)
            except RuntimeError:
                # Transient TLS drops are common on grsai nodes; a failed poll
                # is not a failed job. Wait and try the next poll.
                time.sleep(poll_interval)
                continue
            status = str(result.get("status") or "")
            if status == "succeeded":
                for item in result.get("results", []) or []:
                    if isinstance(item, dict) and item.get("url"):
                        urls.append(str(item["url"]))
                return urls
            if status in ("failed", "violation"):
                raise RuntimeError(
                    f"grsai 任务失败（{status}）：{str(result.get('error') or '')[:200]}")
            time.sleep(poll_interval)
        raise RuntimeError("grsai 任务轮询超时，未完成")

    def _call(self, profile: dict[str, Any], key: str, *, prompt: str,
              images: list[str], aspect: str | None, size: str | None,
              n: int, timeout: int) -> list[GeneratedImage]:
        model = (profile.get("default_model") or "nano-banana-pro").strip()
        body: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "images": images,
            "replyType": "async",
        }
        if aspect:
            body["aspectRatio"] = aspect
        if size and str(size).upper() in ("1K", "2K", "4K", "0.5K", "512"):
            token = str(size).upper()
            body["imageSize"] = "512" if token in ("0.5K", "512") else token

        output: list[GeneratedImage] = []
        last_error: RuntimeError | None = None
        for root in self._nodes(profile):
            try:
                urls: list[str] = []
                for _ in range(max(1, n)):
                    urls.extend(self._submit_and_wait(
                        root, key, body, timeout, poll_interval=3.0))
                if not urls:
                    raise RuntimeError("grsai 未返回图片链接")
                for url in urls:
                    raw = self._retry(lambda: http_util.request_bytes(url, timeout=120))
                    output.append(GeneratedImage(raw, detect_mime(raw)))
                return output
            except RuntimeError as exc:
                last_error = exc
                text = str(exc)
                if "violation" in text.lower() or "安全" in text:
                    raise  # content policy failure: failover will not help
                continue
        raise last_error or RuntimeError("grsai 所有节点均失败")

    def generate(self, profile: dict[str, Any], key: str, *, prompt: str,
                 size: str = "auto", quality: str | None = None,
                 aspect: str | None = None, n: int = 1,
                 output_format: str = "png", timeout: int = 180) -> list[GeneratedImage]:
        return self._call(profile, key, prompt=prompt, images=[], aspect=aspect,
                          size=size, n=n, timeout=timeout)

    def edit(self, profile: dict[str, Any], key: str, *, prompt: str,
             images: list[bytes], mask: bytes | None = None,
             size: str = "auto", quality: str | None = None,
             aspect: str | None = None, n: int = 1,
             output_format: str = "png", timeout: int = 180) -> list[GeneratedImage]:
        payload_images = [self._data_uri(data) for data in images]
        if mask is not None:
            payload_images.append(self._data_uri(mask))
            prompt = (prompt + "。最后一张图片是编辑蒙版：白色区域表示需要重绘，"
                      "黑色区域保持不变。").strip()
        return self._call(profile, key, prompt=prompt, images=payload_images,
                          aspect=aspect, size=size, n=n, timeout=timeout)
