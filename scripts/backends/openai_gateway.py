"""OpenAI-compatible gateway protocol (Images API).

Works with OpenAI itself and any gateway exposing the same surface:
  GET  {base_url}/models
  POST {base_url}/images/generations
  POST {base_url}/images/edits

`base_url` must include the version path, e.g. https://api.openai.com/v1.
"""
from __future__ import annotations

import json
import base64
from typing import Any

import http_util
from common import detect_mime
from backends.base import BaseBackend, GeneratedImage


class OpenAIGatewayBackend(BaseBackend):
    protocol = "openai"

    @staticmethod
    def _base(profile: dict[str, Any]) -> str:
        base = (profile.get("base_url") or "").strip().rstrip("/")
        if not base:
            raise RuntimeError("该配置缺少接口链接（base_url），请重新运行配置引导")
        return base

    def auth_headers(self, key: str) -> dict[str, str]:
        extra = {}
        return {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "universal-image-gen-skill/1.0",
            **extra,
        }

    def _headers(self, profile: dict[str, Any], key: str) -> dict[str, str]:
        extra = profile.get("extra") or {}
        header_name = extra.get("auth_header", "Authorization")
        prefix = extra.get("auth_prefix", "Bearer ")
        return {
            header_name: f"{prefix}{key}".rstrip(),
            "User-Agent": "universal-image-gen-skill/1.0",
            **({"Content-Type": "application/json"}
               if "Content-Type" not in extra else {}),
        }

    def list_models(self, profile: dict[str, Any], key: str) -> list[str]:
        url = f"{self._base(profile)}/models"
        data = http_util.request_json(url, headers=self._headers(profile, key),
                                      timeout=60)
        ids = []
        for item in data.get("data", []) or []:
            mid = item.get("id") if isinstance(item, dict) else str(item)
            if mid:
                ids.append(str(mid))
        return sorted(set(ids))

    @staticmethod
    def _wants_b64_json(profile: dict[str, Any], model: str) -> bool:
        extra = profile.get("extra") or {}
        if extra.get("force_b64_json"):
            return True
        return model.lower().startswith("dall-e")

    def _parse_images(self, profile: dict[str, Any], key: str,
                      payload: dict, headers: dict[str, str]) -> list[GeneratedImage]:
        out: list[GeneratedImage] = []
        for item in payload.get("data", []) or []:
            if not isinstance(item, dict):
                continue
            b64 = item.get("b64_json")
            if b64:
                raw = base64.b64decode(b64)
                out.append(GeneratedImage(raw, detect_mime(raw),
                                          item.get("revised_prompt")))
                continue
            url = item.get("url")
            if url:
                raw = http_util.request_bytes(url, headers=headers)
                out.append(GeneratedImage(raw, detect_mime(raw),
                                          item.get("revised_prompt")))
        if not out:
            raise RuntimeError("上游未返回图片数据（既无 b64_json 也无 url）")
        return out

    def generate(self, profile: dict[str, Any], key: str, *, prompt: str,
                 size: str = "auto", quality: str | None = None,
                 aspect: str | None = None, n: int = 1,
                 output_format: str = "png", timeout: int = 180) -> list[GeneratedImage]:
        model = profile.get("default_model") or "gpt-image-2.5-sunburst"
        body: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "n": n,
            "size": size or "auto",
            # Always ask for PNG: it is lossless and we save the bytes verbatim.
            "output_format": output_format,
        }
        if quality and quality != "auto":
            body["quality"] = quality
        if self._wants_b64_json(profile, model):
            body["response_format"] = "b64_json"
        headers = self._headers(profile, key)
        payload = http_util.request_json(
            f"{self._base(profile)}/images/generations",
            method="POST", headers=headers,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            timeout=timeout,
        )
        return self._parse_images(profile, key, payload, headers)

    def edit(self, profile: dict[str, Any], key: str, *, prompt: str,
             images: list[bytes], mask: bytes | None = None,
             size: str = "auto", quality: str | None = None,
             aspect: str | None = None, n: int = 1,
             output_format: str = "png", timeout: int = 180) -> list[GeneratedImage]:
        model = profile.get("default_model") or "gpt-image-2.5-sunburst"
        extra = profile.get("extra") or {}
        image_field = extra.get("edit_image_field", "image[]")
        mask_field = extra.get("edit_mask_field", "mask")
        fields: dict[str, str] = {
            "model": model,
            "prompt": prompt,
            "n": str(n),
            "size": size or "auto",
            "output_format": output_format,
        }
        if quality and quality != "auto":
            fields["quality"] = quality
        files: list[tuple[str, str, bytes]] = [
            (image_field, f"source-{i}.png", data) for i, data in enumerate(images)
        ]
        if mask is not None:
            files.append((mask_field, "mask.png", mask))

        headers = self._headers(profile, key)
        body, content_type = http_util.build_multipart(fields, files)
        headers["Content-Type"] = content_type
        url = f"{self._base(profile)}/images/edits"
        try:
            payload = http_util.request_json(url, method="POST", headers=headers,
                                             data=body, timeout=timeout)
        except RuntimeError as exc:
            # Some gateways implement the older singular field names.
            if image_field != "image" and ("400" in str(exc) or "field" in str(exc).lower()):
                files2 = [("image", f"source-{i}.png", d) for i, d in enumerate(images)]
                if mask is not None:
                    files2.append(("mask", "mask.png", mask))
                body2, ct2 = http_util.build_multipart(fields, files2)
                headers["Content-Type"] = ct2
                payload = http_util.request_json(url, method="POST", headers=headers,
                                                 data=body2, timeout=timeout)
            else:
                raise
        return self._parse_images(profile, key, payload, headers)
