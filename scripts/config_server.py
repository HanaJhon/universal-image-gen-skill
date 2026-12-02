"""Local-only configuration console.

The agent opens http://127.0.0.1:<port>/?token=<one-time-token> in its preview
panel. The user types the API key into the browser page; the key travels only
over loopback and is encrypted before being written to disk. It never enters
the chat transcript, so there is nothing for the agent to "mask".
"""
from __future__ import annotations

import argparse
import json
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from backend_registry import get_backend
from common import config_path, load_config
from config import DEFAULT_BASE, add_profile, public_view, remove_profile, set_default_model, use_profile

TOKEN = secrets.token_urlsafe(24)

# Set by POST /api/shutdown; the main loop watches it so the task can end
# cleanly instead of waiting for a Ctrl+C the agent UI may not be able to send.
STOP = threading.Event()
LAST_ACTIVITY = [time.time()]
LAST_SAVE = [0.0]


def _json_bytes(obj: dict) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def _models(protocol: str, base_url: str, key: str) -> list[str]:
    backend = get_backend(protocol)
    return backend.list_models({"base_url": base_url, "extra": {}}, key)


PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>生图接口配置台</title>
<style>
:root{color-scheme:light;font-family:ui-sans-serif,-apple-system,"Segoe UI",sans-serif}
body{margin:0;background:#f6f7f9;color:#1f2328}
.wrap{max-width:880px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:22px;margin:0 0 6px}
.sub{color:#666;font-size:13px;margin-bottom:24px}
.card{background:#fff;border:1px solid #e3e5e8;border-radius:12px;padding:22px;margin-bottom:18px;
 box-shadow:0 1px 2px rgba(0,0,0,.03)}
label{display:block;font-size:13px;font-weight:600;margin:14px 0 6px}
input,select{width:100%;box-sizing:border-box;padding:10px 12px;border:1px solid #d4d7dc;
 border-radius:8px;font-size:14px;background:#fff;color:#1f2328}
input:focus,select:focus{outline:2px solid #4f8cff;border-color:#4f8cff}
button{background:#2f6fed;color:#fff;border:0;border-radius:8px;padding:10px 16px;
 font-size:14px;font-weight:600;cursor:pointer;margin-top:16px}
button.sec{background:#eef2f8;color:#24406e}
button:disabled{opacity:.55;cursor:default}
.row{display:flex;gap:12px;flex-wrap:wrap;align-items:end}
.row>div{flex:1;min-width:220px}
.msg{white-space:pre-wrap;font-size:13px;margin-top:12px;color:#334}
.ok{color:#0a7d3c}.err{color:#c0392b}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}
th,td{text-align:left;padding:9px 8px;border-bottom:1px solid #eceef1}
th{color:#666;font-weight:600}
code{background:#f2f4f7;padding:2px 6px;border-radius:5px;font-size:12px}
.badge{display:inline-block;background:#e8f2e8;color:#13723b;border-radius:20px;padding:2px 9px;font-size:11px}
.badge.g{background:#e8efff;color:#2856b8}
.hint{font-size:12px;color:#6b7280;margin-top:10px;line-height:1.6}
.done{max-width:560px;margin:80px auto;text-align:center}
.done h1{font-size:20px;margin:0 0 10px}
</style></head><body><div class="wrap">
<h1>生图接口配置台</h1>
<div class="sub">本页仅监听本机 127.0.0.1。密钥不会进入聊天窗口，落盘时加密存储。</div>

<div class="card">
  <h2 style="font-size:16px;margin:0">新增 / 修改接口</h2>
  <div class="row">
    <div><label>协议</label><select id="protocol">
      <option value="openai">OpenAI 通用网关协议（默认）</option>
      <option value="gemini">Gemini 原生协议</option>
    </select></div>
    <div><label>接口链接</label><input id="baseUrl" placeholder="https://api.openai.com/v1"></div>
  </div>
  <label>API 密钥</label>
  <input id="apiKey" type="password" autocomplete="off" placeholder="仅在本机浏览器内使用，不会发送给聊天窗口">
  <div class="row" style="margin-top:14px">
    <button id="fetchBtn" class="sec">拉取模型</button>
    <button id="saveBtn">保存配置</button>
    <button id="doneBtn" class="sec">完成配置</button>
  </div>
  <div class="hint">配置写入磁盘后即可点「完成配置」结束这个任务；退出不影响之后切换配置或改默认模型。</div>
  <label>默认模型</label>
  <select id="model"><option value="">（先拉取模型，或直接输入）</option></select>
  <input id="modelManual" placeholder="也可直接输入模型名，优先级高于下拉框">
  <label>配置名称</label><input id="name" placeholder="留空自动生成，如 openai-1">
  <label style="display:flex;gap:8px;align-items:center">
    <input id="setActive" type="checkbox" checked style="width:auto"> 保存后设为当前配置
  </label>
  <div id="msg" class="msg"></div>
</div>

<div class="card">
  <h2 style="font-size:16px;margin:0 0 8px">已有配置</h2>
  <table><thead><tr><th>名称</th><th>协议</th><th>默认模型</th><th>密钥</th><th>操作</th></tr></thead>
  <tbody id="profiles"></tbody></table>
  <div id="msg2" class="msg"></div>
</div>
</div>
<script>
const TOKEN = new URLSearchParams(location.search).get('token') || '';
const $ = id => document.getElementById(id);
const DEFAULT_URL = {openai:'https://api.openai.com/v1', gemini:'https://generativelanguage.googleapis.com'};
$('protocol').addEventListener('change', () => { $('baseUrl').placeholder = DEFAULT_URL[$('protocol').value]; });
function say(id, text, ok){ const el=$(id); el.className='msg '+(ok?'ok':'err'); el.textContent=text; }
async function api(path, body){
  const r = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json','X-UIG-Token':TOKEN},
    body: JSON.stringify(body||{})});
  return await r.json();
}
async function refresh(){
  const r = await fetch('/api/profiles?token='+encodeURIComponent(TOKEN));
  const d = await r.json();
  if(!d.ok){ say('msg2', d.error||'读取失败', false); return; }
  const tb = $('profiles'); tb.innerHTML='';
  (d.profiles||[]).forEach(p=>{
    const tr=document.createElement('tr');
    tr.innerHTML = `<td><b>${p.name}</b> ${p.name===d.active_profile?'<span class="badge">当前</span>':''}</td>
      <td><span class="badge ${p.protocol==='gemini'?'g':''}">${p.protocol}</span></td>
      <td>${p.default_model||'<i>未设置</i>'}</td><td>${p.key}</td>
      <td><button class="sec" data-use="${p.name}">切换</button>
          <button class="sec" data-del="${p.name}">删除</button></td>`;
    tb.appendChild(tr);
  });
  tb.querySelectorAll('[data-use]').forEach(b=>b.onclick=async()=>{
    const d=await api('/api/use',{name:b.dataset.use}); say('msg2',d.ok?'已切换当前配置':d.error,d.ok); refresh();
  });
  tb.querySelectorAll('[data-del]').forEach(b=>b.onclick=async()=>{
    if(!confirm('删除配置 '+b.dataset.del+'？'))return;
    const d=await api('/api/delete',{name:b.dataset.del}); say('msg2',d.ok?'已删除':d.error,d.ok); refresh();
  });
}
$('fetchBtn').onclick = async () => {
  const key=$('apiKey').value.trim();
  if(!key){ say('msg','请先填写 API 密钥',false); return; }
  say('msg','正在拉取模型…',true); $('fetchBtn').disabled=true;
  try{
    const d=await api('/api/models',{protocol:$('protocol').value,
      base_url:$('baseUrl').value.trim()||DEFAULT_URL[$('protocol').value], key});
    if(!d.ok){ say('msg',d.error||'拉取失败',false); return; }
    const sel=$('model'); sel.innerHTML='';
    const hints=['image','banana','flux','seedream','gpt-image','dall'];
    const pref=(d.models||[]).filter(m=>hints.some(h=>m.toLowerCase().includes(h)));
    const list=[...(new Set([...pref,...(d.models||[])])),...[]];
    list.slice(0,120).forEach((m,i)=>{
      const o=document.createElement('option');o.value=m;o.textContent=m;
      if(i===0)o.selected=true;sel.appendChild(o);
    });
    say('msg',`拉取到 ${(d.models||[]).length} 个模型，已把生图相关模型排在前面。`,true);
  }finally{ $('fetchBtn').disabled=false; }
};
$('saveBtn').onclick = async () => {
  const key=$('apiKey').value.trim();
  if(!key){ say('msg','请先填写 API 密钥',false); return; }
  const d=await api('/api/save',{
    protocol:$('protocol').value,
    base_url:$('baseUrl').value.trim()||DEFAULT_URL[$('protocol').value],
    key, model:$('modelManual').value.trim()||$('model').value,
    name:$('name').value.trim(), set_active:$('setActive').checked});
  if(d.ok){ say('msg',`已保存配置「${d.profile.name}」。可以继续新增/切换，或点「完成配置」结束任务。`,true);
    $('apiKey').value=''; refresh(); }
  else say('msg',d.error||'保存失败',false);
};
$('doneBtn').onclick = async () => {
  $('doneBtn').disabled=true;
  let d={};
  try{ d = await api('/api/shutdown', {}); }catch(e){}
  const n = (d.profiles||[]).length;
  document.body.innerHTML = `<div class="wrap"><div class="card done">
    <h1>配置已完成</h1>
    <div class="sub">${n? '已保存 '+n+' 个配置。' : ''}配置台已退出，这个任务可以结束了。</div>
    <div class="hint">密钥已加密落盘，退出不会影响之后切换配置或改默认模型。<br>
    需要再改配置时重新运行 serve-config 即可。</div></div></div>`;
};
refresh();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authed(self) -> bool:
        parsed = urlparse(self.path)
        q = parse_qs(parsed.query)
        token = self.headers.get("X-UIG-Token") or (q.get("token") or [""])[0]
        if token != TOKEN:
            self._send(403, _json_bytes({"ok": False, "error": "访问令牌无效"}))
            return False
        return True

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        LAST_ACTIVITY[0] = time.time()
        parsed = urlparse(self.path)
        if parsed.path == "/":
            if not self._authed():
                return
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif parsed.path == "/api/profiles":
            if not self._authed():
                return
            cfg = load_config()
            self._send(200, _json_bytes({
                "ok": True,
                "config_path": str(config_path()),
                "active_profile": cfg.get("active_profile"),
                "profiles": [public_view(p) for p in cfg["profiles"].values()],
            }))
        else:
            self._send(404, _json_bytes({"ok": False, "error": "not found"}))

    def do_POST(self):
        LAST_ACTIVITY[0] = time.time()
        if not self._authed():
            return
        parsed = urlparse(self.path)
        body = self._body()
        try:
            if parsed.path == "/api/models":
                models = _models(body.get("protocol", "openai"),
                                 body.get("base_url", ""), body.get("key", ""))
                result = {"ok": True, "models": models}
            elif parsed.path == "/api/save":
                p = add_profile(body.get("name", ""), body.get("protocol", "openai"),
                                body.get("base_url", ""), body.get("key", ""),
                                body.get("model", ""), bool(body.get("set_active")))
                LAST_SAVE[0] = time.time()
                result = {"ok": True, "profile": public_view(p)}
            elif parsed.path == "/api/use":
                p = use_profile(body.get("name", ""))
                result = {"ok": True, "active_profile": p["name"]}
            elif parsed.path == "/api/model":
                p = set_default_model(body.get("name", ""), body.get("model", ""))
                result = {"ok": True, "profile": public_view(p)}
            elif parsed.path == "/api/delete":
                remove_profile(body.get("name", ""))
                result = {"ok": True, "removed": body.get("name")}
            elif parsed.path == "/api/shutdown":
                cfg = load_config()
                result = {"ok": True, "closed": True,
                          "profiles": [public_view(p) for p in cfg["profiles"].values()],
                          "active_profile": cfg.get("active_profile"),
                          "config_path": str(config_path())}
            else:
                result = {"ok": False, "error": "not found"}
        except Exception as exc:
            result = {"ok": False, "error": str(exc)}
        self._send(200, _json_bytes(result))
        if parsed.path == "/api/shutdown":
            STOP.set()

    def log_message(self, fmt, *args):
        pass  # never log request bodies or headers


def _bind(host: str, port: int) -> ThreadingHTTPServer:
    """Bind the console, falling back to a free port if `port` is taken.

    A previous console that was never stopped must not block the next run.
    """
    try:
        return ThreadingHTTPServer((host, port), Handler)
    except OSError:
        if port == 0:
            raise
        server = ThreadingHTTPServer((host, 0), Handler)
        print(f"端口 {port} 已被占用，改用 {server.server_address[1]}。", flush=True)
        return server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="imagegen serve-config")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--idle-timeout", type=int, default=900,
                    help="无任何页面操作时自动退出的秒数，0 表示不自动退出（默认 900）")
    ap.add_argument("--exit-after-save", type=int, default=0,
                    help="保存成功后 N 秒自动退出，0 表示不自动退出（默认 0）")
    args = ap.parse_args(argv)

    LAST_ACTIVITY[0] = time.time()
    server = _bind(args.host, args.port)
    url = f"http://{args.host}:{server.server_address[1]}/?token={TOKEN}"
    print("配置台已启动：" + url, flush=True)
    print("在页面里填写接口链接与密钥，保存后点「完成配置」即可结束本任务。", flush=True)
    print("配置写入磁盘后即生效，退出不影响之后切换配置或改默认模型。", flush=True)

    threading.Thread(target=server.serve_forever, daemon=True).start()
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()

    reason = "手动结束"
    try:
        while not STOP.wait(1.0):
            if args.exit_after_save and LAST_SAVE[0] \
                    and time.time() - LAST_SAVE[0] >= args.exit_after_save:
                reason = f"保存后 {args.exit_after_save}s 自动退出"
                break
            if args.idle_timeout and time.time() - LAST_ACTIVITY[0] >= args.idle_timeout:
                reason = f"{args.idle_timeout}s 无操作自动退出"
                break
    except KeyboardInterrupt:
        reason = "Ctrl+C"
    finally:
        STOP.set()
        try:
            server.shutdown()
        finally:
            server.server_close()

    cfg = load_config()
    print(json.dumps({
        "ok": True, "closed": True, "reason": reason,
        "config_path": str(config_path()),
        "active_profile": cfg.get("active_profile"),
        "profiles": [public_view(p) for p in cfg["profiles"].values()],
    }, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
