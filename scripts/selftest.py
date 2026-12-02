"""Offline self-test: mocks both protocols and exercises the whole pipeline.

No real API key or network access is used.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
)
PNG_B64 = base64.b64encode(PNG_1PX).decode("ascii")


class MockHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, obj: dict):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/v1/models"):
            self._send({"data": [{"id": "gpt-image-test"}, {"id": "gpt-image-2.5-sunburst"}]})
        elif self.path.startswith("/v1beta/models"):
            self._send({"models": [{"name": "models/gemini-2.5-flash-image"}]})
        else:
            self._send({"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        if self.path.endswith("/images/generations") or self.path.endswith("/images/edits"):
            self._send({"data": [{"b64_json": PNG_B64}]})
        elif "generateContent" in self.path:
            self._send({"candidates": [{"content": {"parts": [
                {"inlineData": {"mimeType": "image/png", "data": PNG_B64}}
            ]}}]})
        else:
            self._send({"error": "not found"})


def _args(base: str, protocol: str, profile: str, out: str) -> argparse.Namespace:
    return argparse.Namespace(
        prompt="测试提示词：一只橘猫", image=None, mask=None, request_file=None,
        profile=profile, protocol=protocol if protocol else None, model=None,
        size="auto", aspect=None, quality=None, n=1, format="png",
        out=out, filename="test-" + protocol, timeout=30,
    )


def main() -> int:
    results: list[dict] = []

    with tempfile.TemporaryDirectory(prefix="uig-selftest-") as td:
        root = Path(td)
        os.environ["UNIVERSAL_IMAGE_GEN_CONFIG"] = str(root / "profiles.json")

        import config as config_mod
        import imagegen
        import secret_store

        server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        try:
            # 1. secret store round-trip
            ref = secret_store.put_secret("selftest", "sk-test-1234567890")
            assert secret_store.get_secret({"secret": ref}) == "sk-test-1234567890"
            results.append({"case": "密钥加密存储/读取", "passed": True,
                            "detail": ref.get("kind")})

            # 2. add two profiles, model discovery, switching
            for proto, url in (("openai", base + "/v1"), ("gemini", base)):
                from backends import get_backend
                models = get_backend(proto).list_models({"base_url": url, "extra": {}}, "test-key")
                assert models, f"{proto} 模型列表为空"
                config_mod.add_profile("selftest-" + proto, proto, url, "test-key",
                                       models[0], False, models)
            cfg = config_mod.load_config()
            assert len(cfg["profiles"]) == 2
            config_mod.use_profile("selftest-gemini")
            assert config_mod.load_config()["active_profile"] == "selftest-gemini"
            config_mod.set_default_model("selftest-openai", "gpt-image-test")
            results.append({"case": "多配置/切换/默认模型", "passed": True,
                            "detail": "2 个配置，切换与改模型均成功"})

            # 3. generation through both protocols, bytes must be verbatim
            for proto, profile in (("openai", "selftest-openai"), ("gemini", "selftest-gemini")):
                out = str(root / ("out-" + proto))
                rc = imagegen.cmd_generate(_args(base, proto, profile, out))
                assert rc == 0, f"{proto} 生成失败"
                images = list(Path(out).glob("test-*.png"))
                assert images, f"{proto} 未保存图片"
                assert images[0].read_bytes() == PNG_1PX, f"{proto} 图片字节被改写"
                assert (Path(out) / "studio.html").exists()
                assert (Path(out) / "preview.md").exists()
                results.append({"case": f"{proto} 协议生成 + 原图字节保真 + 预览台",
                                "passed": True, "detail": str(images[0].name)})

            # 4. request-file round-trip (inpaint)
            req = {
                "version": 1, "source": "", "prompt": "重绘测试", "mode": "inpaint",
                "crop": None,
                "outpaint": {"w": 1, "h": 1, "l": 0, "r": 0, "t": 0, "b": 0, "data": ""},
                "mask_openai": {"data": "data:image/png;base64," + PNG_B64},
                "mask_gemini": {"data": "data:image/png;base64," + PNG_B64},
            }
            rq = root / "request.json"
            rq.write_text(json.dumps(req), encoding="utf-8")
            out = str(root / "out-request")
            a = _args(base, "openai", "selftest-openai", out)
            a.request_file = str(rq)
            a.prompt = ""
            assert imagegen.cmd_generate(a) == 0
            results.append({"case": "编辑请求续作（局部重绘）", "passed": True,
                            "detail": "工作台 JSON → 后端 edit()"})

            config_mod.remove_profile("selftest-gemini")
            assert len(config_mod.load_config()["profiles"]) == 1
            results.append({"case": "删除配置", "passed": True, "detail": "剩余 1 个配置"})
        finally:
            server.shutdown()
            server.server_close()

    print(json.dumps({"ok": True, "cases": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(json.dumps({"ok": False, "error": repr(exc)}, ensure_ascii=False))
        raise SystemExit(1)
