"""Build the preview / editing workbench HTML for a generated image.

The original file bytes are embedded as a base64 data URI and offered for
download verbatim -- the browser does not re-encode the original.
"""
from __future__ import annotations

import base64
import html
import json
from pathlib import Path

TEMPLATE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>生图预览与编辑台</title>
<style>
:root{color-scheme:light;font-family:ui-sans-serif,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
 --bg:#f6f7f9;--card:#fff;--line:#e3e5e8;--ink:#1f2328;--muted:#6a737d;--blue:#2f6fed}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink)}
header{background:var(--card);border-bottom:1px solid var(--line);padding:14px 22px;display:flex;
 align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
header h1{font-size:17px;margin:0}header .meta{font-size:12px;color:var(--muted);margin-top:4px}
.wrap{max-width:1360px;margin:0 auto;padding:18px 20px 40px;display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;box-shadow:0 1px 2px rgba(0,0,0,.03)}
.stage{padding:12px;display:flex;flex-direction:column;gap:10px}
.toolbar{display:flex;gap:8px;flex-wrap:wrap;padding:8px;border-bottom:1px solid var(--line);align-items:center}
button{background:#eef2f8;color:#24406e;border:1px solid #dbe3ef;border-radius:8px;padding:7px 12px;
 font-size:13px;font-weight:600;cursor:pointer}
button:hover{background:#e4ecfa}button.on{background:var(--blue);color:#fff;border-color:var(--blue)}
button.primary{background:#0a7d3c;color:#fff;border-color:#0a7d3c}
canvas#view{width:100%;height:auto;background:
 linear-gradient(45deg,#eceef1 25%,transparent 25%,transparent 75%,#eceef1 75%),
 linear-gradient(45deg,#eceef1 25%,transparent 25%,transparent 75%,#eceef1 75%);
 background-size:20px 20px;background-position:0 0,10px 10px;border:1px solid var(--line);border-radius:8px;
 touch-action:none;cursor:crosshair;display:block}
.hint{font-size:12px;color:var(--muted);padding:0 4px}
.side{padding:16px;display:flex;flex-direction:column;gap:14px;height:max-content}
.side h2{font-size:14px;margin:0;padding-bottom:8px;border-bottom:1px solid var(--line)}
label{font-size:12px;font-weight:600;color:#445;display:block;margin-bottom:5px}
textarea,input[type=text],input[type=number]{width:100%;border:1px solid #d4d7dc;border-radius:8px;
 padding:8px 10px;font-size:13px;background:#fff;color:var(--ink)}
textarea{resize:vertical;min-height:76px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.msg{font-size:12px;color:var(--muted);white-space:pre-wrap;line-height:1.6}
a.dl{display:block;text-align:center;background:#0a7d3c;color:#fff;text-decoration:none;
 border-radius:8px;padding:9px;font-size:13px;font-weight:600;margin-top:2px}
code{font-size:11px;background:#f2f4f7;padding:1px 5px;border-radius:4px;word-break:break-all}
@media(max-width:900px){.wrap{grid-template-columns:1fr}}
</style></head><body>
<header><div><h1>生图预览与编辑台</h1>
<div class="meta">原图保留原始字节 · 协议 __PROTOCOL__ · 模型 __MODEL__ · 配置 __PROFILE__</div></div>
<div class="meta">源文件：<code>__FILENAME__</code></div></header>
<div class="wrap">
  <div class="card stage">
    <div class="toolbar">
      <button id="tPan" class="on">✥ 平移</button>
      <button id="tCrop">▧ 裁剪</button>
      <button id="tBrush">✎ 画笔蒙版</button>
      <button id="tOut">⬚ 扩图</button>
      <span style="flex:1"></span>
      <button id="fit">适应窗口</button><button id="oneone">1:1</button>
      <button id="zoomIn">＋</button><button id="zoomOut">－</button>
      <button id="undo">撤销</button>
    </div>
    <canvas id="view" width="960" height="640"></canvas>
    <div class="hint" id="hint">拖动可平移；选择工具后按住鼠标在图片上操作。所有导出均为 PNG。</div>
  </div>
  <div class="card side">
    <h2>原图</h2>
    <a class="dl" id="dlOriginal" download="__FILENAME__" href="__IMAGE_URI__">↓ 下载原图（无损，未重编码）</a>
    <div class="msg">原始字节 SHA-256：<code>__SHA__</code><br>尺寸：<span id="dims">—</span></div>

    <h2>裁剪</h2>
    <div class="msg">选“裁剪”后在图上框选区域。</div>
    <button id="doCrop">导出裁剪图</button>

    <h2>局部重绘蒙版</h2>
    <label>画笔大小 <span id="brushVal">40</span> px（原图像素）</label>
    <input id="brush" type="text" value="40" readonly style="display:none">
    <input id="brushRange" type="range" min="8" max="200" value="40" style="width:100%">
    <div class="msg">选“画笔蒙版”涂白要重绘的区域，再导出蒙版。</div>
    <div class="grid"><button id="doMask">导出蒙版</button><button id="clearMask">清空蒙版</button></div>

    <h2>扩图（Outpaint）</h2>
    <div class="grid">
      <div><label>左</label><input id="padL" type="number" value="256" min="0"></div>
      <div><label>右</label><input id="padR" type="number" value="256" min="0"></div>
      <div><label>上</label><input id="padT" type="number" value="256" min="0"></div>
      <div><label>下</label><input id="padB" type="number" value="256" min="0"></div>
    </div>
    <button id="doOut">导出扩图画布与蒙版</button>

    <h2>交给 Agent 续作</h2>
    <label>编辑提示词</label>
    <textarea id="prompt" placeholder="例如：把框选区域改成落日下的玻璃温室，保留原有光影">__PROMPT__</textarea>
    <button class="primary" id="doRequest">导出编辑请求 JSON</button>
    <div class="msg" id="msg">把下载的 <code>.uig-request.json</code> 拖进对话，或告诉 Agent 它的路径，即可继续局部重绘 / 裁剪 / 扩图。</div>
  </div>
</div>
<script>
const $ = id => document.getElementById(id);
const img = new Image();
img.onload = () => { fit(); $('dims').textContent = img.naturalWidth + ' × ' + img.naturalHeight; };
img.src = '__IMAGE_URI__';

const view = $('view'), ctx = view.getContext('2d');
const mask = document.createElement('canvas'), mctx = mask.getContext('2d');
const state = {tool:'pan', scale:1, ox:0, oy:0, crop:null, drawing:false, panning:false,
               last:null, history:[], out:null, maskPainted:false};
function toImg(p){ return {x:(p.x-state.ox)/state.scale, y:(p.y-state.oy)/state.scale}; }
function pos(e){ const r=view.getBoundingClientRect();
  return {x:(e.clientX-r.left)*view.width/r.width, y:(e.clientY-r.top)*view.height/r.height}; }
function fit(){ if(!img.naturalWidth)return;
  state.scale=Math.min(view.width/img.naturalWidth,view.height/img.naturalHeight)*0.94;
  state.ox=(view.width-img.naturalWidth*state.scale)/2;
  state.oy=(view.height-img.naturalHeight*state.scale)/2; draw(); }
function draw(){ ctx.clearRect(0,0,view.width,view.height);
  if(!img.naturalWidth)return;
  ctx.drawImage(img,state.ox,state.oy,img.naturalWidth*state.scale,img.naturalHeight*state.scale);
  ctx.save(); ctx.globalAlpha=.5;
  ctx.drawImage(mask,state.ox,state.oy,img.naturalWidth*state.scale,img.naturalHeight*state.scale);
  ctx.restore();
  if(state.crop){ const c=state.crop; ctx.strokeStyle='#2f6fed';ctx.lineWidth=2;ctx.setLineDash([6,4]);
    ctx.strokeRect(state.ox+c.x*state.scale,state.oy+c.y*state.scale,c.w*state.scale,c.h*state.scale);
    ctx.setLineDash([]); }
  if(state.out){ const o=state.out; ctx.strokeStyle='#e08020';ctx.lineWidth=2;
    ctx.strokeRect(state.ox+(o.l? -o.l*state.scale:0),state.oy+(o.t? -o.t*state.scale:0),
      (img.naturalWidth+o.l+o.r)*state.scale,(img.naturalHeight+o.t+o.b)*state.scale); }
}
function snapshot(){ state.history.push(mask.toDataURL()); if(state.history.length>20)state.history.shift(); }
function setTool(t){ state.tool=t; ['tPan','tCrop','tBrush','tOut'].forEach(id=>$(id).classList.remove('on'));
  $({pan:'tPan',crop:'tCrop',brush:'tBrush',out:'tOut'}[t]).classList.add('on');
  $('hint').textContent={pan:'拖动平移图片',crop:'在图片上拖拽框选要保留的区域',
    brush:'在图片上涂抹要重绘的区域；白色=重绘区',out:'调整右侧四边扩展像素后导出画布'}[t]; }
['tPan','tCrop','tBrush','tOut'].forEach(id=>$(id).onclick=()=>setTool(
  {tPan:'pan',tCrop:'crop',tBrush:'brush',tOut:'out'}[id]));
$('fit').onclick=fit;
$('oneone').onclick=()=>{state.scale=1;state.ox=(view.width-img.naturalWidth)/2;
  state.oy=(view.height-img.naturalHeight)/2;draw();};
$('zoomIn').onclick=()=>{state.scale*=1.2;draw();};
$('zoomOut').onclick=()=>{state.scale/=1.2;draw();};
$('brushRange').oninput=e=>{$('brushVal').textContent=e.target.value;};
$('undo').onclick=()=>{const d=state.history.pop();if(!d)return;const im=new Image();
  im.onload=()=>{mctx.clearRect(0,0,mask.width,mask.height);mctx.drawImage(im,0,0);draw();};im.src=d;};
$('clearMask').onclick=()=>{snapshot();mctx.clearRect(0,0,mask.width,mask.height);draw();};

view.addEventListener('pointerdown',e=>{
  if(!img.naturalWidth)return; view.setPointerCapture(e.pointerId);
  const p=pos(e), ip=toImg(p); state.drawing=true;state.panning=true;state.last=ip;
  if(state.tool==='crop'){state.crop={x:ip.x,y:ip.y,w:0,h:0};}
  if(state.tool==='brush'){ if(!mask.width){mask.width=img.naturalWidth;mask.height=img.naturalHeight;}
    state.maskPainted=true;snapshot();mctx.strokeStyle='#fff';mctx.lineCap='round';mctx.lineJoin='round';
    mctx.lineWidth=Number($('brushRange').value);mctx.beginPath();mctx.moveTo(ip.x,ip.y); }
});
view.addEventListener('pointermove',e=>{
  if(!state.drawing)return; const p=pos(e),ip=toImg(p);
  if(state.tool==='pan'){ state.ox+=ip.x-state.last.x; state.oy+=ip.y-state.last.y;
    state.last=toImg(p); draw(); return; }
  if(state.tool==='crop'){state.crop.w=ip.x-state.crop.x;state.crop.h=ip.y-state.crop.y;draw();return;}
  if(state.tool==='brush'){mctx.lineTo(ip.x,ip.y);mctx.stroke();mctx.beginPath();mctx.moveTo(ip.x,ip.y);draw();}
});
view.addEventListener('pointerup',()=>{state.drawing=false;
  if(state.crop&&(Math.abs(state.crop.w)<4||Math.abs(state.crop.h)<4))state.crop=null;draw();});

function dataURI(canvas){return canvas.toDataURL('image/png');}
function saveURI(uri,name){const a=document.createElement('a');a.href=uri;a.download=name;
  document.body.appendChild(a);a.click();a.remove();}
function normCrop(){const c=state.crop;if(!c)return null;
  const x=Math.max(0,Math.min(c.x,c.x+c.w)),y=Math.max(0,Math.min(c.y,c.y+c.h));
  const w=Math.min(img.naturalWidth-x,Math.abs(c.w)),h=Math.min(img.naturalHeight-y,Math.abs(c.h));
  return w>4&&h>4?{x:Math.round(x),y:Math.round(y),w:Math.round(w),h:Math.round(h)}:null;}
function cropCanvas(){const c=normCrop();if(!c)return null;const cv=document.createElement('canvas');
  cv.width=c.w;cv.height=c.h;cv.getContext('2d').drawImage(img,c.x,c.y,c.w,c.h,0,0,c.w,c.h);return cv;}
function outCanvas(){const l=+$('padL').value||0,r=+$('padR').value||0,t=+$('padT').value||0,b=+$('padB').value||0;
  const cv=document.createElement('canvas');cv.width=img.naturalWidth+l+r;cv.height=img.naturalHeight+t+b;
  cv.getContext('2d').drawImage(img,l,t);return {cv,l,r,t,b};}
function maskPair(){const mk=(white)=>{const cv=document.createElement('canvas');
  cv.width=img.naturalWidth;cv.height=img.naturalHeight;const c=cv.getContext('2d');
  c.fillStyle='#000';c.fillRect(0,0,cv.width,cv.height);
  c.globalCompositeOperation=white?'source-over':'destination-out';c.drawImage(mask,0,0);return cv;};
  return {openai:mk(false),gemini:mk(true)};}

$('doCrop').onclick=()=>{const cv=cropCanvas();if(!cv){$('msg').textContent='请先框选裁剪区域';return;}
  saveURI(dataURI(cv),'crop.png');};
$('doMask').onclick=()=>{const p=maskPair();saveURI(dataURI(p.openai),'mask-openai.png');
  setTimeout(()=>saveURI(dataURI(p.gemini),'mask-gemini.png'),400);};
$('doOut').onclick=()=>{const o=outCanvas();saveURI(dataURI(o.cv),'outpaint.png');
  const mp=maskPair();setTimeout(()=>saveURI(dataURI(mp.openai),'outpaint-mask-openai.png'),400);
  setTimeout(()=>saveURI(dataURI(mp.gemini),'outpaint-mask-gemini.png'),800);};
$('doRequest').onclick=()=>{
  const crop=cropCanvas(),out=outCanvas(),mp=maskPair();
  const padded=(+$('padL').value||0)+(+$('padR').value||0)+(+$('padT').value||0)+(+$('padB').value||0);
  const mode=state.tool==='crop'&&crop?'crop':state.tool==='brush'&&state.maskPainted?'inpaint':
             state.tool==='out'&&padded>0?'outpaint':'generate';
  const payload={version:1,source:'__FILENAME__',prompt:$('prompt').value.trim(),mode,
    crop:crop?{w:crop.width,h:crop.height,data:dataURI(crop)}:null,
    outpaint:{w:out.cv.width,h:out.cv.height,l:out.l,r:out.r,t:out.t,b:out.b,data:dataURI(out.cv)},
    mask_openai:dataURI(mp.openai),mask_gemini:dataURI(mp.gemini),
    hint:'mask-openai: 透明=重绘区；mask-gemini: 白色=重绘区'};
  const blob=new Blob([JSON.stringify(payload,null,2)],{type:'application/json'});
  const uri=URL.createObjectURL(blob);saveURI(uri,'edit-request.uig-request.json');
  setTimeout(()=>URL.revokeObjectURL(uri),3000);
  $('msg').innerHTML='已导出编辑请求。把该文件拖进对话，或告诉 Agent 路径即可续作。';
};
</script></body></html>"""


def _uri(path: Path) -> str:
    data = path.read_bytes()
    mime = "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime = "image/webp"
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def build_studio(image_path: Path, out_path: Path, *, profile: str,
                 protocol: str, model: str, prompt: str = "", sha: str = "") -> Path:
    uri = _uri(image_path)
    page = (TEMPLATE
            .replace("__IMAGE_URI__", uri)
            .replace("__FILENAME__", html.escape(image_path.name))
            .replace("__PROTOCOL__", html.escape(protocol))
            .replace("__MODEL__", html.escape(model or ""))
            .replace("__PROFILE__", html.escape(profile or ""))
            .replace("__SHA__", html.escape(sha or ""))
            .replace("__PROMPT__", html.escape(prompt or "")))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
    return out_path


def build_preview_md(image_path: Path, out_path: Path, *, studio_path: Path,
                     prompt: str = "") -> Path:
    text = (f"# 生图结果\n\n"
            f"![生成图片]({image_path.name})\n\n"
            f"- 原图：`{image_path}`\n"
            f"- 交互预览与编辑台：[{studio_path.name}]({studio_path.name})\n")
    if prompt:
        text += f"- 提示词：{prompt}\n"
    out_path.write_text(text, encoding="utf-8")
    return out_path
