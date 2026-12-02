# universal-image-gen

一个跨 Agent 的生图 Skill：**OpenAI 通用网关协议优先，Gemini 原生协议按需切换**，输出原图字节原样保留，并在对话窗口里给出可交互的预览与编辑台（裁剪、画笔局部重绘、扩图、下载原图）。

基于开放的 [Agent Skills](https://agentskills.io/specification) `SKILL.md` 格式，一份目录可被 Claude Code、Codex CLI、Gemini CLI、WorkBuddy、Cursor、OpenClaw、Amp、DeepSeek Harness 等共用。

## 特性

- 双协议：OpenAI 兼容网关（默认）/ Gemini 原生 `generateContent`（仅用户指定时切换）
- 原图不重编码：上游返回什么字节就落盘什么字节，报告里附 SHA-256
- 对话内预览：PNG 原图 + 自包含 `studio.html` 编辑台，点开即可看原图、存原图
- 主流快捷编辑：裁剪、画笔蒙版局部重绘、四边扩图，导出编辑请求给 Agent 续作
- 多配置：可建多个两种协议的配置，切换配置、切换配置内默认模型
- 密钥安全：密钥不进聊天记录；Windows 用 DPAPI、其他平台优先用系统钥匙串
- 零三方依赖：Python 3.10+ 标准库即可运行

## 安装

仓库根目录**就是** skill 目录（名字必须为 `universal-image-gen`，与 `SKILL.md` 的 `name` 一致）。

一键安装到已检测到的主流 Agent：

```bash
# macOS / Linux / Git Bash
bash install.sh [--project /path/to/project] [--copy]

# Windows PowerShell
powershell -ExecutionPolicy Bypass -File install.ps1 [-Project <path>] [-Link]
```

或者手动克隆到目标目录：

```bash
git clone <this-repo> ~/.workbuddy/skills/universal-image-gen      # WorkBuddy
git clone <this-repo> ~/.claude/skills/universal-image-gen        # Claude Code
git clone <this-repo> ~/.codex/skills/universal-image-gen         # Codex CLI
git clone <this-repo> ~/.gemini/skills/universal-image-gen        # Gemini CLI
git clone <this-repo> ~/.dsh/skills/universal-image-gen           # DeepSeek Harness
git clone <this-repo> ~/.agents/skills/universal-image-gen        # Codex / OpenCode / DSH 共用
```

安装后重启 Agent，让它重新扫描 skills 目录。

## 配置（密钥不进对话）

启动本机配置台：

```bash
python scripts/imagegen.py serve-config
```

Agent 打开终端打印的 `http://127.0.0.1:<port>/?token=...`，用户在浏览器页面里填接口链接、密钥、拉取模型、选默认模型、命名配置。流程：

**协议 → 接口链接 → 密钥 → 拉取模型 → 默认模型 → 配置命名 → 完成**

终端向导（隐藏输入）也可以：

```bash
python scripts/setup_wizard.py
```

> 关于“密钥打码”：密钥一旦粘贴进聊天，消息原文就已经存在，Agent 无法可靠地事后打码。本项目的做法是**从源头不让密钥进入对话**——浏览器本机页面 / 隐藏终端输入，落盘再加密。若已经粘贴过，请立即去服务商后台吊销该密钥。

配置存储在 `~/.config/universal-image-gen/profiles.json`，可用 `UNIVERSAL_IMAGE_GEN_CONFIG` 覆盖。

## 使用

对话里直接说“画一只雨夜窗台上的橘猫”，Agent 会加载 `SKILL.md` 并执行：

```bash
python scripts/imagegen.py generate --prompt "..." --out ./imagegen-output
```

显式指定 Gemini 原生协议：

```bash
python scripts/imagegen.py generate --prompt "..." --protocol gemini --aspect 1:1
```

从工作台导出的编辑请求续作：

```bash
python scripts/imagegen.py generate --request-file ./edit-request.uig-request.json --out ./out
```

配置管理：

```bash
python scripts/imagegen.py config list
python scripts/imagegen.py config use NAME
python scripts/imagegen.py config model NAME MODEL
python scripts/imagegen.py config remove NAME
```

自检（mock 两个协议，不需要真实密钥或网络）：

```bash
python scripts/selftest.py
```

## 输出目录

| 文件 | 说明 |
|---|---|
| `image.png` | 原图，上游字节原样写入，未重编码 |
| `studio.html` | 自包含预览与编辑台，内嵌原图 |
| `preview.md` | Markdown 图片链接，供支持内联预览的 Agent 使用 |

## 文档

- [SKILL.md](SKILL.md) — Agent 行为指令
- [references/protocols.md](references/protocols.md) — 两种协议细节
- [references/configuration.md](references/configuration.md) — 配置与密钥存储
- [references/editing.md](references/editing.md) — 编辑与蒙版约定

## License

MIT
