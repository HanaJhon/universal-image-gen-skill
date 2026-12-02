"""Gemini native protocol (generateContent / inlineData).

Only used when the user explicitly asks for Gemini native, or when the active
profile itself is a Gemini profile.
"""
from __future__ import annotations

import base64
import json
import urllib.parse
from typing import Any

import http_util
from common import detect_mime
from backends.base import BaseBackend, GeneratedImage


class GeminiNativeBackend(BaseBackend):
    protocol = "gemini"
    DEFAULT_BASE = "https://generativelanguage.googleapis.com"

    @staticmethod
    def _base(profile: dict[str, Any]) -> str:
        base = (profile.get("base_url") or GeminiNativeBackend.DEFAULT_BASE).strip().rstrip("/")
        return base

    @staticmethod
    def _model_name(profile: dict[str, Any]) -> str:
        model = (profile.get("default_model") or "gemini-2.5-flash-image").strip()
        return model[len("models/"):] if model.startswith("models/") else model

    def _auth(self, profile: dict[str, Any], key: str) -> tuple[dict[str, str], str]:
        extra = profile.get("extra") or {}
        mode = extra.get("auth_mode", "header")
        if mode == "query":
            return ({"User-Agent": "universal-image-gen-skill/1.0"},
                    f"?key={urllib.parse.quote(key, safe='')}")
        return ({"x-goog-api-key": key,
                 "User-Agent": "universal-image-gen-skill/1.0"}, "")

    def list_models(self, profile: dict[str, Any], key: str) -> list[str]:
        headers, query = self._auth(profile, key)
        data = http_util.request_json(f"{self._base(profile)}/v1beta/models{query}",
                                      headers=headers, timeout=60)
        ids = []
        for item in data.get("models", []) or []:
            name = item.get("name", "") if isinstance(item, dict) else str(item)
            if name:
                ids.append(name[len("models/"):] if name.startswith("models/") else name)
        return sorted(set(ids))

    @staticmethod
    def _generation_config(profile: dict[str, Any], *, aspect: str | None,
                           size: str | None) -> dict[str, Any]:
        extra = profile.get("extra") or {}
        cfg: dict[str, Any] = {
            "responseModalities": extra.get("response_modalities", ["TEXT", "IMAGE"]),
        }
        image_cfg: dict[str, Any] = {}
        if aspect:
            image_cfg["aspectRatio"] = aspect
        if size and str(size).upper() in ("1K", "2K", "4K"):
            image_cfg["imageSize"] = str(size).upper()
        if image_cfg:
            cfg["imageConfig"] = image_cfg
        return cfg

    def _call(self, profile: dict[str, Any], key: str, parts: list[dict], *,
              aspect: str | None, size: str | None, timeout: int) -> list[GeneratedImage]:
        headers, query = self._auth(profile, key)
        headers["Content-Type"] = "application/json"
        body = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": self._generation_config(profile, aspect=aspect, size=size),
        }
        model = self._model_name(profile)
        url = (f"{self._base(profile)}/v1beta/models/{urllib.parse.quote(model, safe='')}"
               f":generateContent{query}")
        payload = http_util.request_json(url, method="POST", headers=headers,
                                         data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                         timeout=timeout)
        images: list[GeneratedImage] = []
        texts: list[str] = []
        for candidate in payload.get("candidates", []) or []:
            for part in (candidate.get("content", {}) or {}).get("parts", []) or []:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    raw = base64.b64decode(inline["data"])
                    images.append(GeneratedImage(
                        raw, inline.get("mimeType") or inline.get("mime_type") or detect_mime(raw)))
                elif part.get("text"):
                    texts.append(str(part["text"]))
        if not images:
            snippet = " ".join(texts)[:300] or "无文本说明"
            raise RuntimeError(f"Gemini 未返回图片，可能触发安全策略或模型不支持生图：{snippet}")
        return images

    def generate(self, profile: dict[str, Any], key: str, *, prompt: str,
                 size: str = "auto", quality: str | None = None,
                 aspect: str | None = None, n: int = 1,
                 output_format: str = "png", timeout: int = 180) -> list[GeneratedImage]:
        # Gemini generates one image per generateContent call.
        results: list[GeneratedImage] = []
        for _ in range(max(1, n)):
            results.extend(self._call(profile, key, [{"text": prompt}],
                                      aspect=aspect, size=size, timeout=timeout))
        return results

    def edit(self, profile: dict[str, Any], key: str, *, prompt: str,
             images: list[bytes], mask: bytes | None = None,
             size: str = "auto", quality: str | None = None,
             aspect: str | None = None, n: int = 1,
             output_format: str = "png", timeout: int = 180) -> list[GeneratedImage]:
        if not images:
            raise RuntimeError(" Gemini 图生图至少需要一张输入图片")
        parts: list[dict[str, Any]] = [{"text": prompt}]
        for data in images:
            parts.append({"inlineData": {"mimeType": detect_mime(data),
                                         "data": base64.b64encode(data).decode("ascii")}})
        if mask is not None:
            parts.append({"text": "最后一张图片是编辑蒙版：白色区域表示需要重绘，黑色区域保持不变。"})
            parts.append({"inlineData": {"mimeType": detect_mime(mask),
                                         "data": base64.b64encode(mask).decode("ascii")}})
        results: list[GeneratedImage] = []
        for _ in range(max(1, n)):
            results.extend(self._call(profile, key, parts,
                                      aspect=aspect, size=size, timeout=timeout))
        return results
