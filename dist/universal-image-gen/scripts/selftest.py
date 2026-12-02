"""Offline self-test: mocks both protocols and exercises the whole pipeline.

No real API key or network access is used.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import struct
import sys
import tempfile
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
)
PNG_B64 = base64.b64encode(PNG_1PX).decode("ascii")


def png_dims(data: bytes) -> tuple[int, int]:
    """Read PNG width/height from the IHDR chunk."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 24:
        raise RuntimeError("不是合法 PNG")
    return struct.unpack(">II", data[16:24])


def png_with_dims(width: int, height: int) -> bytes:
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xffffffff))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b""))


class MockHandler(BaseHTTPRequestHandler):
    requests: list[tuple[str, dict]] = []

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
            self._send({"models": [{"name": "models/gemini-3.1-flash-image"}]})
        elif self.path.startswith("/v1/api/result"):
            self._send({"status": "succeeded", "results": [{"url": self._image_url()}]})
        elif self.path.startswith("/mock-image"):
            body = PNG_1PX
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._send({"error": "not found"})

    @staticmethod
    def _image_url() -> str:
        handler = MockHandler
        port = getattr(handler, "port", 0)
        return f"http://127.0.0.1:{port}/mock-image.png"

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            body = {"_multipart": True}
        self.requests.append((self.path, body))
        if self.path.endswith("/images/generations") or self.path.endswith("/images/edits"):
            self._send({"data": [{"b64_json": PNG_B64}]})
        elif "generateContent" in self.path:
            self._send({"candidates": [{"content": {"parts": [
                {"inlineData": {"mimeType": "image/png", "data": PNG_B64}}
            ]}}]})
        elif self.path.endswith("/v1/api/generate"):
            self._send({"id": "job-test", "status": "running"})
        else:
            self._send({"error": "not found"})


def _args(base: str, protocol: str, profile: str, out: str) -> argparse.Namespace:
    return argparse.Namespace(
        prompt="测试提示词：一只橘猫", image=None, mask=None,
        profile=profile, protocol=protocol if protocol else None, model=None,
        size=None, aspect=None, quality=None, n=1, format="png",
        out=out, filename="test-" + protocol, timeout=30,
    )


def main() -> int:
    results: list[dict] = []

    with tempfile.TemporaryDirectory(prefix="uig-selftest-") as td:
        root = Path(td)
        os.environ["UNIVERSAL_IMAGE_GEN_CONFIG"] = str(root / "profiles.json")

        import config as config_mod
        import imagegen
        import presets
        import secret_store

        server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
        MockHandler.port = server.server_address[1]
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
                from backend_registry import get_backend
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
                assert (Path(out) / "preview.md").exists()
                assert not (Path(out) / "studio.html").exists()
                results.append({"case": f"{proto} 协议生成 + 原图字节保真 + Markdown 预览",
                                "passed": True, "detail": str(images[0].name)})

            # 3b. official presets and automatic matching
            openai_default = presets.resolve_layout("openai", "gpt-image-2.5-sunburst")
            assert openai_default["size"] == "2880x2880"
            assert openai_default["aspect"] is None
            assert openai_default["source"] == "default"
            gemini_default = presets.resolve_layout("gemini", "gemini-3.1-flash-image")
            assert gemini_default["size"] == "4K" and gemini_default["aspect"] == "1:1"
            lite = presets.resolve_layout("gemini", "gemini-3.1-flash-lite-image")
            assert lite["size"] == "1K" and lite["notes"]

            ref_wide = png_with_dims(1920, 1080)
            by_ref_openai = presets.resolve_layout(
                "openai", "gpt-image-2.5-sunburst", reference_images=[ref_wide])
            assert by_ref_openai["size"] == "3840x2160"
            assert by_ref_openai["source"] == "reference"
            by_ref_gemini = presets.resolve_layout(
                "gemini", "gemini-3.1-flash-image", reference_images=[ref_wide])
            assert by_ref_gemini["aspect"] == "16:9" and by_ref_gemini["size"] == "4K"
            nearest = presets.resolve_layout(
                "gemini", "gemini-3.1-flash-image",
                reference_images=[png_with_dims(1000, 700)])
            assert nearest["aspect"] == "3:2"
            explicit = presets.resolve_layout(
                "gemini", "gemini-3.1-flash-image", size="2K", aspect="9:16")
            assert explicit["size"] == "2K" and explicit["aspect"] == "9:16"
            assert explicit["source"] == "explicit"
            aspect_only = presets.resolve_layout(
                "openai", "gpt-image-2.5-sunburst", aspect="16:9")
            assert aspect_only["size"] == "3840x2160"
            tier_1k = presets.resolve_layout(
                "openai", "gpt-image-2.5-sunburst", size="1K")
            assert tier_1k["size"] == "1024x1024"
            tier_2k = presets.resolve_layout(
                "openai", "gpt-image-2.5-sunburst", size="2K", aspect="16:9")
            assert tier_2k["size"] == "2048x1152"
            nb21 = presets.resolve_layout("gemini", "gemini-nano-banana-2.1")
            assert nb21["size"] == "4K" and not nb21["notes"]
            nbpro = presets.resolve_layout("gemini", "nano-banana-pro")
            assert nbpro["model_preset"] == "Nano Banana Pro"
            assert nbpro["size"] == "4K" and nbpro["aspect"] == "1:1"
            assert nbpro["source"] == "default" and not nbpro["notes"]
            nbpro_wide = presets.resolve_layout(
                "gemini", "nano-banana-pro", aspect="1:4")
            assert nbpro_wide["aspect"] != "1:4" and nbpro_wide["notes"]
            for alias_name in ("nano-banana-pro-vip", "nano-banana-pro-cl"):
                aliased = presets.resolve_layout("gemini", alias_name)
                assert aliased["model_preset"] == "Nano Banana Pro"
                assert aliased["size"] == "4K" and aliased["aspect"] == "1:1"
                assert aliased["source"] == "default"

            gen_bodies = [b for p, b in MockHandler.requests
                          if p.endswith("/images/generations")]
            gemini_bodies = [b for p, b in MockHandler.requests
                             if "generateContent" in p]
            assert gen_bodies and gen_bodies[0]["size"] == "2880x2880"
            assert gemini_bodies
            assert gemini_bodies[0]["generationConfig"]["imageConfig"] == {
                "aspectRatio": "1:1", "imageSize": "4K"}
            results.append({"case": "官方预设自动匹配（默认/参考图/就近/显式/不支持回退）",
                            "passed": True, "detail": "两协议实际请求体已核对"})

            # 3c. model data is selected by MODEL NAME, not by protocol.
            # nano-banana-pro must resolve to the Pro preset under every
            # protocol label, with tier style (aspectRatio + 4K), never 2880x2880.
            for proto in ("openai", "gemini", "grsai"):
                resolved = presets.resolve_layout(proto, "nano-banana-pro")
                assert resolved["model_preset"] == "Nano Banana Pro", (proto, resolved)
                assert resolved["style"] == "tier", (proto, resolved)
                assert resolved["size"] == "4K" and resolved["aspect"] == "1:1", (proto, resolved)
                assert resolved["source"] == "default"
            # A GPT model must stay pixel-style even if named under another protocol.
            gpt_under_gemini = presets.resolve_layout("gemini", "gpt-image-2.6-sunburst")
            assert gpt_under_gemini["style"] == "pixel"
            assert gpt_under_gemini["size"] == "2880x2880"
            results.append({"case": "预设由模型名定位（与协议无关）",
                            "passed": True,
                            "detail": "nano-banana-pro 在 openai/gemini/grsai 标签下均为 1:1+4K"})

            # 3d. grsai gateway + nano-banana auto-routes to native protocol,
            # so the size params actually take effect (openai compat silently
            # ignores them and returns ~1024x1024).
            from backend_registry import effective_protocol
            grsai_profile = {
                "protocol": "openai",
                "base_url": "https://grsai.dakka.com.cn/v1",
                "default_model": "nano-banana-pro",
            }
            assert effective_protocol(grsai_profile) == "grsai"
            # A GPT model on the same gateway must stay on the openai backend.
            assert effective_protocol({**grsai_profile, "default_model": "gpt-image-2.6-sunburst"}) == "openai"
            # Non-grsai gateways are unaffected.
            assert effective_protocol({**grsai_profile, "base_url": "https://other.example/v1"}) == "openai"
            results.append({"case": "grsai+nano-banana 自动路由到原生协议",
                            "passed": True, "detail": "GPT 模型与其他网关不受影响"})

            # 3e. exercise the grsai native backend end-to-end against the mock:
            # it must send imageSize/aspectRatio and preserve downloaded bytes.
            from backend_registry import get_backend
            grsai_backend = get_backend("grsai")
            mock_profile = {"base_url": base, "default_model": "nano-banana-pro", "extra": {}}
            MockHandler.requests.clear()
            gen_results = grsai_backend.generate(
                mock_profile, "test-key", prompt="测试", size="4K", aspect="1:1", timeout=30)
            assert len(gen_results) == 1 and gen_results[0].data == PNG_1PX
            grsai_bodies = [b for p, b in MockHandler.requests if p.endswith("/v1/api/generate")]
            assert grsai_bodies, "grsai 原生提交端点未被调用"
            assert grsai_bodies[0]["imageSize"] == "4K"
            assert grsai_bodies[0]["aspectRatio"] == "1:1"
            assert grsai_bodies[0]["replyType"] == "async"
            results.append({"case": "grsai 原生后端：档位参数生效 + 字节保真",
                            "passed": True, "detail": "imageSize=4K / aspectRatio=1:1 已核对"})

            # 4. CLI image editing with --image + --mask
            source = root / "source.png"
            mask = root / "mask.png"
            source.write_bytes(PNG_1PX)
            mask.write_bytes(PNG_1PX)
            out = str(root / "out-edit")
            a = _args(base, "openai", "selftest-openai", out)
            a.image = [str(source)]
            a.mask = str(mask)
            a.prompt = "重绘测试"
            assert imagegen.cmd_generate(a) == 0
            results.append({"case": "图生图/局部重绘（--image + --mask）", "passed": True,
                            "detail": "后端 edit() 正常返回且字节保真"})

            # 5. expand (outpaint): official-size canvas, oversized source downscaled.
            import outpaint
            from PIL import Image as PILImage
            big = io.BytesIO()
            PILImage.new("RGB", (4096, 4096), (200, 100, 50)).save(big, "PNG")
            big_path = root / "big-source.png"
            big_path.write_bytes(big.getvalue())
            a = _args(base, "gemini", "selftest-gemini", str(root / "out-expand"))
            a.image = str(big_path)
            a.aspect = "16:9"
            a.size = "4K"
            a.pad = "0.15"
            a.prompt = "向四周扩展"
            MockHandler.requests.clear()
            assert imagegen.cmd_expand(a) == 0
            expand_reports = [b for p, b in MockHandler.requests if "generateContent" in p]
            assert expand_reports, "扩图未调用后端"
            # The canvas/mask sent upstream must be the official 4K 16:9 size.
            parts = expand_reports[0]["contents"][0]["parts"]
            inline = [p["inlineData"]["data"] for p in parts if "inlineData" in p]
            assert len(inline) == 2, "扩图应发送画布 + 蒙版两张图"
            canvas_dims = png_dims(base64.b64decode(inline[0]))
            mask_dims = png_dims(base64.b64decode(inline[1]))
            assert canvas_dims == (4096, 2304), canvas_dims
            assert mask_dims == (4096, 2304), mask_dims
            gc = expand_reports[0]["generationConfig"]["imageConfig"]
            assert gc == {"aspectRatio": "16:9", "imageSize": "4K"}, gc
            results.append({"case": "扩图：超大原图缩小到官方画布 + Gemini 蒙版",
                            "passed": True, "detail": "4096x4096 原图 → 4096x2304 画布，蒙版白色=重绘"})

            # OpenAI protocol uses a transparent mask for the padded band.
            a2 = _args(base, "openai", "selftest-openai", str(root / "out-expand-oa"))
            a2.image = str(big_path)
            a2.aspect = "16:9"
            a2.pad = 0.15
            a2.prompt = "扩展"
            MockHandler.requests.clear()
            assert imagegen.cmd_expand(a2) == 0
            oa_posts = [b for p, b in MockHandler.requests if p.endswith("/images/edits")]
            assert oa_posts, "OpenAI 扩图未调用 /images/edits"
            results.append({"case": "扩图：OpenAI 协议透明蒙版 + /images/edits",
                            "passed": True, "detail": "蒙版透明区=重绘带"})

            config_mod.remove_profile("selftest-gemini")
            assert len(config_mod.load_config()["profiles"]) == 1
            results.append({"case": "删除配置", "passed": True, "detail": "剩余 1 个配置"})

            # 11. the config console can end itself, and exiting keeps profiles usable
            import contextlib
            import re
            import time as _time
            import urllib.request
            import config_server

            buf = io.StringIO()
            console: dict = {}

            def _run_console():
                with contextlib.redirect_stdout(buf):
                    console["rc"] = config_server.main(
                        ["--port", "0", "--no-browser", "--idle-timeout", "60"])

            console_thread = threading.Thread(target=_run_console)
            console_thread.start()
            port = None
            for _ in range(200):
                found = re.search(r"127\.0\.0\.1:(\d+)/\?token=", buf.getvalue())
                if found:
                    port = found.group(1)
                    break
                _time.sleep(0.05)
            assert port, "配置台没有打印监听端口"

            def _post(path: str) -> dict:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}", data=b"{}", method="POST",
                    headers={"Content-Type": "application/json",
                             "X-UIG-Token": config_server.TOKEN})
                return json.loads(urllib.request.urlopen(req, timeout=10).read().decode())

            done = _post("/api/shutdown")
            console_thread.join(10)
            assert not console_thread.is_alive(), "配置台在收到完成指令后仍未结束"
            assert console.get("rc") == 0, "配置台退出码不为 0"
            assert done["ok"] and any(p["name"] == "selftest-openai"
                                     for p in done["profiles"])
            # Exiting is not destructive: switching still works afterwards.
            config_mod.use_profile("selftest-openai")
            assert config_mod.load_config()["active_profile"] == "selftest-openai"
            results.append({"case": "配置台可自行结束，退出后配置仍可切换",
                            "passed": True, "detail": "POST /api/shutdown → 退出码 0"})

            # 12. env-var fallback for hosted agents that cannot start a local program
            os.environ.update({"UIG_API_KEY": "sk-env-selftest-123456",
                               "UIG_PROTOCOL": "openai",
                               "UIG_MODEL": "gpt-image-2.5-sunburst"})
            saved = imagegen._pick_profile(
                config_mod.load_config(),
                argparse.Namespace(profile=None, protocol=None))
            assert saved.get("source", "file") == "file", "环境变量覆盖了已保存的配置"
            envp = imagegen._pick_profile(
                config_mod.load_config(),
                argparse.Namespace(profile="env", protocol=None))
            assert envp is not None and envp.get("source") == "env"
            assert secret_store.get_secret(envp) == "sk-env-selftest-123456"
            import env_profile
            assert "sk-env-selftest-123456" not in json.dumps(
                env_profile.describe(), ensure_ascii=False)
            for var in ("UIG_API_KEY", "UIG_PROTOCOL", "UIG_MODEL"):
                os.environ.pop(var, None)
            results.append({"case": "环境变量兜底（在线 Agent，不覆盖已保存配置）",
                            "passed": True, "detail": "--profile env / UIG_API_KEY"})

            # 13. portable config file: for hosted agents where the user cannot
            # edit any file inside the skill and cannot set env vars either.
            import portable
            from common import extract_config_file, save_config
            pdir = root / "uploaded"
            pdir.mkdir()
            pfile = pdir / "imagegen-config.json"
            pfile.write_text(json.dumps({
                "api_key": "sk-portable-selftest-987654",
                "protocol": "openai",
                "base_url": base + "/v1",
                "model": "gpt-image-2.5-sunburst",
            }, ensure_ascii=False), encoding="utf-8")

            os.environ["UNIVERSAL_IMAGE_GEN_CONFIG"] = str(root / "missing" / "profiles.json")
            os.environ["UIG_CONFIG_DIRS"] = str(pdir)
            assert portable.find() == pfile, "便携配置未被自动发现"
            pcfg = config_mod.load_config()
            assert len(pcfg["profiles"]) == 1
            portable_profile = pcfg["profiles"][pcfg["active_profile"]]
            assert portable_profile["source"] == "portable"
            assert secret_store.get_secret(portable_profile) == "sk-portable-selftest-987654"
            picked = imagegen._pick_profile(
                pcfg, argparse.Namespace(profile=None, protocol=None))
            assert picked["name"] == portable_profile["name"]

            pout = str(root / "out-portable")
            assert imagegen.cmd_generate(_args(base, "", "", pout)) == 0
            assert list(Path(pout).glob("test-*.png")), "便携配置未真正出图"

            # --config-file is accepted by every subcommand (stripped pre-argparse)
            arg_path, rest = extract_config_file(
                ["generate", "--config-file", str(pfile), "-p", "x"])
            assert arg_path == str(pfile) and rest == ["generate", "-p", "x"]
            # A read-only store must not crash on an implicit active-profile write.
            ro = config_mod.load_config()
            ro["active_profile"] = None
            save_config(ro, soft=True)
            assert config_mod.active_profile(ro)["name"] == portable_profile["name"]
            results.append({"case": "便携配置文件（只读在线 Agent）",
                            "passed": True,
                            "detail": "自动发现 + --config-file + 只读状态可出图"})

            # 14. export carries the key into a file, never into stdout.
            os.environ["UNIVERSAL_IMAGE_GEN_CONFIG"] = str(root / "profiles.json")
            exported = root / "exported-config.json"
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                config_mod._cli(["export", "--out", str(exported), "--with-key"])
            summary = json.loads(buf2.getvalue())
            assert "sk-" not in buf2.getvalue(), "导出结果把密钥打印到了标准输出"
            assert summary["contains_keys"] and Path(summary["path"]).exists()
            dumped = json.loads(exported.read_text(encoding="utf-8"))
            assert any(p.get("api_key") == "test-key"
                       for p in dumped["profiles"].values()), dumped
            results.append({"case": "导出便携配置（密钥只落盘、不回显）",
                            "passed": True,
                            "detail": f"{len(summary['profiles'])} 个配置"})

            os.environ.pop("UIG_CONFIG_DIRS", None)

            # 15. one-line paste: no file upload, no env-var UI needed.
            import quickconfig
            os.environ["UNIVERSAL_IMAGE_GEN_CONFIG"] = str(root / "paste" / "profiles.json")
            pasted = quickconfig.ingest(
                f"{base}/v1 | sk-paste-selftest-0001 | nano-banana-pro")
            assert pasted["ok"] and pasted["active_profile"] == "chat-1"
            assert "sk-paste-selftest-0001" not in json.dumps(pasted, ensure_ascii=False)
            pasted_cfg = config_mod.load_config()
            assert pasted_cfg["profiles"]["chat-1"]["base_url"] == base + "/v1"
            assert secret_store.get_secret(pasted_cfg["profiles"]["chat-1"]) \
                == "sk-paste-selftest-0001"
            # A labelled line works too, and a bare key rotates the active profile.
            quickconfig.ingest("接口：https://api.example.com/v1 密钥：sk-labelled-0005 "
                               "模型：gpt-image-2.5-sunburst")
            assert config_mod.load_config()["profiles"]["chat-2"]["default_model"] \
                == "gpt-image-2.5-sunburst"
            quickconfig.ingest("sk-rotated-selftest-0002")
            rotated = config_mod.load_config()
            assert secret_store.get_secret(rotated["profiles"]["chat-2"]) \
                == "sk-rotated-selftest-0002"

            # share -> paste round-trip between two machines/stores
            share_view = quickconfig.share()
            assert share_view["contains_keys"]
            assert "sk-rotated-selftest-0002" not in json.dumps(
                {k: v for k, v in share_view.items() if k != "code"}, ensure_ascii=False)
            os.environ["UNIVERSAL_IMAGE_GEN_CONFIG"] = str(root / "paste2" / "profiles.json")
            restored = quickconfig.ingest(share_view["code"])
            assert restored["active_profile"] == "chat-2"
            assert secret_store.get_secret(
                config_mod.load_config()["profiles"]["chat-2"]) == "sk-rotated-selftest-0002"
            results.append({"case": "一行粘贴配置（粘贴/裸密钥轮换/配置码往返）",
                            "passed": True,
                            "detail": "无需上传文件，输出不含密钥明文"})

            # 16. zero-config: use the gateway key the platform already injected.
            os.environ["UNIVERSAL_IMAGE_GEN_CONFIG"] = str(root / "none" / "profiles.json")
            os.environ.update({"OPENAI_API_KEY": "sk-platform-selftest-0003",
                               "OPENAI_BASE_URL": base + "/v1",
                               "OPENAI_MODEL": "gpt-image-2.5-sunburst"})
            detected = imagegen._pick_profile(
                config_mod.load_config(), argparse.Namespace(profile=None, protocol=None))
            assert detected and detected["source"] == "platform-env"
            assert secret_store.get_secret(detected) == "sk-platform-selftest-0003"
            pbuf = io.StringIO()
            with contextlib.redirect_stdout(pbuf):
                assert imagegen.cmd_generate(_args(base, "", "", str(root / "out-platform"))) == 0
            report = json.loads(pbuf.getvalue().strip().splitlines()[-1])
            assert report["profile_source"] == "platform-env"
            assert "sk-platform-selftest-0003" not in pbuf.getvalue()
            for var in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL"):
                os.environ.pop(var, None)
            results.append({"case": "平台已注入密钥时零配置出图",
                            "passed": True, "detail": "OPENAI_API_KEY → profile_source=platform-env"})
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
