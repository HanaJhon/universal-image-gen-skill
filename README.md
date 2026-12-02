# universal-image-gen

一个跨 Agent 的生图 Skill：**OpenAI 通用网关协议优先，Gemini 原生协议按需切换**，输出原图字节原样保留，并在对话窗口里给出原图预览。

基于开放的 [Agent Skills](https://agentskills.io/specification) `SKILL.md` 格式，一份目录可被 Claude Code、Codex CLI、Gemini CLI、WorkBuddy、Cursor、OpenClaw、Amp、DeepSeek Harness 等共用。

## 特性

- 双协议：OpenAI 兼容网关（默认）/ Gemini 原生 `generateContent`（仅用户指定时切换）
- 原图不重编码：上游返回什么字节就落盘什么字节，报告里附 SHA-256
- 对话内预览：PNG 原图 + `preview.md` Markdown 链接，点开即可查看、保存原图
- 图生图/局部重绘：用 `--image` + `--mask` 交给后端处理（无内置编辑器）
- 扩图（outpaint）：`expand` 命令按模型官方尺寸出画布；**原图超过官方尺寸时先等比缩小**，留出扩图边距后再扩展
- 官方尺寸预设：按所选模型名（而非协议）自动匹配分辨率与比例；无要求时默认 1:1 + 4K，有参考图时按参考图比例就近匹配
- grsai 网关自适应：grsai + nano-banana 自动改走原生任务接口，4K 真正生效（兼容接口会静默降到 1K）
- 多配置：可建多个两种协议的配置，切换配置、切换配置内默认模型
- 在线 Agent 可用：平台已注入密钥时零配置直接用；否则发一行 `地址 | 密钥 | 模型` 或一行 `uig1:` 配置码，`config paste` 即完成，不需要上传文件
- 密钥安全：密钥不进聊天记录；Windows 用 DPAPI、其他平台优先用系统钥匙串
- 零三方依赖：Python 3.10+ 标准库即可运行

## 安装

仓库根目录**就是** skill 目录：`SKILL.md` 直接位于根目录，名字 `universal-image-gen` 与目录名一致，可被所有支持 Agent Skills 的宿主直接发现。

### 方式一：npx 一条命令（推荐，跨 Agent 通用，需 Node.js 18+）

```bash
# 自动识别本机已安装的 Agent，装到全部用户级目录
npx skills add HanaJhon/universal-image-gen-skill -g -y

# 只装到指定 Agent（-a 可重复）
npx skills add HanaJhon/universal-image-gen-skill -g -y \
  -a claude-code -a codex -a cursor -a gemini-cli

# 项目级安装（去掉 -g）；查看详情用 --list，查看已安装用 npx skills list
npx skills add HanaJhon/universal-image-gen-skill -y
```

### 方式二：仓库自带脚本（不依赖 Node，一次装到所有主流 Agent）

```bash
# macOS / Linux / Git Bash
bash install.sh [--project /path/to/project] [--copy]

# Windows PowerShell
powershell -ExecutionPolicy Bypass -File install.ps1 [-Project <path>] [-Link]
```

### 方式三：按 Agent 手动克隆（最可控）

| Agent | 安装路径（macOS / Linux / Git Bash） |
|---|---|
| WorkBuddy | `~/.workbuddy/skills/universal-image-gen` |
| Claude Code | `~/.claude/skills/universal-image-gen` |
| OpenAI Codex CLI | `~/.codex/skills/universal-image-gen` |
| Gemini CLI | `~/.gemini/skills/universal-image-gen` |
| Cursor（项目级） | `<项目>/.cursor/skills/universal-image-gen` |
| OpenClaw | `~/.openclaw/skills/universal-image-gen` |
| Amp | `~/.config/amp/skills/universal-image-gen` |
| DeepSeek Harness | `~/.dsh/skills/universal-image-gen` |
| DeepSeek TUI | `~/.deepseek/skills/universal-image-gen` |
| Codex / OpenCode / DSH 共用 | `~/.agents/skills/universal-image-gen` |

命令模板：

```bash
git clone https://github.com/HanaJhon/universal-image-gen-skill.git <上表路径>
```

Windows PowerShell 把 `~` 换成 `$env:USERPROFILE`（CMD 用 `%USERPROFILE%`）。WorkBuddy 也可直接在对话里说：“帮我安装 HanaJhon/universal-image-gen-skill 这个 skill”。

完整命令、各 Agent 目录优先级与验证步骤见 [references/installation.md](references/installation.md)。安装后重启 Agent，让它重新扫描 skills 目录。`install.sh` / `install.ps1` 会自动装到上表所有位置；也可以只挑需要的目录手动放一份。

## 各主流 Agent 使用方式

所有 Agent 读的是**同一份 `SKILL.md`**，行为一致：默认走 OpenAI 通用网关，只有你说“用 Gemini 原生协议”才切换；生成后用该 Agent 支持的方式展示原图。触发词写在 `description` 里，所以大多数情况下**直接用自然语言说需求即可**，不必记命令。

| Agent | 技能目录 | 手动触发 | 自动触发 |
|---|---|---|---|
| WorkBuddy | `~/.workbuddy/skills/` | 在技能列表选择 | ✅ |
| Claude Code | `~/.claude/skills/` | `/universal-image-gen` | ✅ |
| OpenAI Codex CLI | `~/.codex/skills/` 或 `~/.agents/skills/` | `$universal-image-gen` | ✅ |
| Gemini CLI | `~/.gemini/skills/` | `/skills list` 查看后按提示激活 | ✅（需开启实验功能） |
| DeepSeek Harness | `~/.dsh/skills/` 或 `~/.agents/skills/` | `/universal-image-gen` | ✅ |
| DeepSeek TUI | `~/.deepseek/skills/` | 技能名调用 | ✅ |
| Cursor | 项目 `.cursor/skills/` | 在对话中描述需求 | 部分版本支持 |
| OpenClaw | `~/.openclaw/skills/` | 技能名或自然语言 | ✅ |
| Amp | `~/.config/amp/skills/` | 技能名或自然语言 | ✅ |

### WorkBuddy

安装到 `~/.workbuddy/skills/universal-image-gen`。直接在对话里说“画一只雨夜窗台上的橘猫”即可；说“配置生图接口”会进入本机浏览器配置引导。生成完成后会把 `image.png` 交给文件预览，点开即可浏览和保存原图。

### Claude Code

安装到 `~/.claude/skills/universal-image-gen`。默认既会自动匹配，也能手动调用：

```
/universal-image-gen 画一只赛博朋克风格的橘猫
```

输入 `/` 可在命令菜单里看到它。团队共享可把同一目录放进项目的 `.claude/skills/`。Claude Code 会把 `${CLAUDE_SKILL_DIR}` 展开为技能目录，但本技能统一用“SKILL.md 所在目录”的表述，不依赖该变量。

### OpenAI Codex CLI

安装到 `~/.codex/skills/` 和共用的 `~/.agents/skills/`。显式调用用 `$` 前缀，或用 `/skills` 查看列表：

```
$universal-image-gen 画一只赛博朋克风格的橘猫
```

也可以直接说“帮我生成一张图片”让它按 description 自动选中。仓库根目录的 `openai.yaml` 提供 Codex 的 UI 元数据，其他 Agent 会忽略它。想禁用可用 `~/.codex/config.toml` 里的 `[[skills.config]]` 设置 `enabled = false`。

### Gemini CLI

安装到 `~/.gemini/skills/`。技能属于实验功能，若列表里看不到，先在 `/settings` 里搜索“skills”并开启 `experimental.skills`，或执行：

```
/skills list
/skills reload
```

然后在对话里描述需求（例如“生成一张 16:9 的城市夜景”），Gemini 会识别并**先征求你的同意**再加载完整技能。也可从仓库直接安装：

```bash
gemini skills install https://github.com/HanaJhon/universal-image-gen-skill
```

注意：这里是“Gemini CLI 这个 Agent”，和“让技能使用 Gemini 原生生图协议”是两件事。想切换生图后端仍要明确说“用 Gemini 原生协议”。

### DeepSeek Harness（dsh）

安装到 `~/.dsh/skills/` 和共用的 `~/.agents/skills/`。两者都受支持，优先级是项目 `.dsh/skills/` > 项目 `.agents/skills/` > 用户 `~/.dsh/skills/` > 用户 `~/.agents/skills/`。

```
/universal-image-gen 生成一张雨夜橘猫
```

Harness 只扫描技能根目录一层，所以 `SKILL.md` 必须直接位于 `universal-image-gen/` 下（本仓库结构已满足）。description 是模型判断要不要加载的唯一依据，已写好触发词。

### DeepSeek TUI

安装到 `~/.deepseek/skills/`。按技能名调用，或直接描述任务；安装后重启 TUI 使其重新发现技能。也可用 `/skill install` 从 GitHub 安装。

### Cursor / OpenClaw / Amp

- **Cursor**：安装到项目级 `.cursor/skills/`（需在安装时传 `--project <项目路径>`）。Cursor 对 SKILL.md 的支持是项目级、部分性的；最稳妥的做法是同时保留 `~/.agents/skills/` 那份，并在对话里直接描述需求。
- **OpenClaw**：安装到 `~/.openclaw/skills/`，按名称或自然语言触发，社区技能格式通用。
- **Amp**：安装到 `~/.config/amp/skills/`，同上。

### 各 Agent 通用的说法

下面这些话在任何 Agent 里都能用，不需要记 CLI 参数：

- “画一只在雨夜窗台上的橘猫，赛博朋克风格” → 用默认 OpenAI 网关生成
- “用 Gemini 原生协议生成一张 16:9 的城市夜景” → 切到 Gemini 后端
- “默认 4K 正方形出图” / “照这张参考图的比例出一张 4K” → 自动匹配官方尺寸预设
- “配置生图接口” → 打开本机浏览器配置引导
- “切换生图配置” / “把默认模型改成 gpt-image-2.6-sunburst” → 管理配置
- “把刚才那张图的左上角改成玻璃温室”（附上原图和蒙版）→ 用 `--image` + `--mask` 续作编辑
- “把这张图扩成 16:9 的 4K”（附上原图）→ 用 `expand`，原图过大时自动先缩小再扩图

配置文件位于用户目录（`~/.config/universal-image-gen/profiles.json`），所以**一次配置，所有 Agent 共用**，不必每个工具重复填密钥。

## 配置（密钥不进对话）

启动本机配置台：

```bash
python scripts/imagegen.py serve-config
```

Agent 打开终端打印的 `http://127.0.0.1:<port>/?token=...`，用户在浏览器页面里填接口链接、密钥、拉取模型、选默认模型、命名配置。流程：

**协议 → 接口链接 → 密钥 → 拉取模型 → 默认模型 → 配置命名 → 完成**

配置完成后点页面里的「完成配置」，这个任务就会结束（退出码 0），不需要 Ctrl+C——有些 Agent 界面发不出 Ctrl+C，任务会一直挂着。也可以启动时加参数：

| 参数 | 作用 |
|---|---|
| `--exit-after-save N` | 保存成功后 N 秒自动退出 |
| `--idle-timeout S` | S 秒无页面操作自动退出，默认 900，`0` 关闭 |
| `--port 0` | 随机空闲端口；默认端口被占用时也会自动改端口，不会启动失败 |

退出时会打印一行 JSON（`closed`、`reason`、`config_path`、`active_profile`、`profiles`），Agent 据此收尾即可。

**退出不影响配置。** 配置台只是一个读写 `profiles.json` 的界面，退出后 `config use`、`config model`、`generate`、`expand` 照常工作，切换配置和改默认模型都不受影响；需要再改配置时重新运行 `serve-config` 即可。

终端向导（隐藏输入）也可以：

```bash
python scripts/setup_wizard.py
```

### 在线 Agent 没有本机程序怎么办

网页版 / 云端 Agent 通常跑不了上面两条交互路径：没有 TTY 跑不了隐藏输入向导，绑定在沙箱 `127.0.0.1` 的配置台也不是你浏览器能访问的地址。按下面的顺序取最省事的一种，**前两种不需要上传文件**：

| 你的环境 | 用哪种 | 你要做的动作 |
|---|---|---|
| 平台已注入 `OPENAI_API_KEY` / `GEMINI_API_KEY` | 零配置，直接用 | 无 |
| 平台没有可用密钥 | 发一行 `接口地址 \| 密钥 \| 模型` | 一条消息 |
| 在意密钥不进聊天记录 | `UIG_*` 变量，或上传配置文件 | 填变量 / 传一个文件 |
| 三者都没有 | 该环境无法使用，改用本地 CLI 类 Agent | — |

**方式 A：零配置。** 很多云端 Agent 自带的模型网关会以 `OPENAI_API_KEY`（可能还有 `OPENAI_BASE_URL`）注入环境变量。技能检测到就直接用，报告里 `profile_source` 为 `platform-env`，你什么都不用配。`python scripts/imagegen.py config env` 可以看到是否命中（`platform_env.available`）。

**方式 B：一句话粘贴（推荐，无需上传）。** 让 Agent 直接说格式，你回一条消息即可：

```
https://api.example.com/v1 | sk-xxxx | nano-banana-pro
```

Agent 内部执行（密钥不经过命令行参数）：

```bash
printf '%s' 'https://api.example.com/v1 | sk-xxxx | nano-banana-pro' \
  | python <skill>/scripts/imagegen.py config paste
```

- 支持：`地址 | 密钥 | 模型`、带标签的文本（`接口：… 密钥：… 模型：…`）、只发一个密钥（轮换当前配置的密钥）、以及 `config share` 生成的一行码。
- 写入位置自动选：正常配置目录 → `$UIG_UPLOAD_DIR` → `/mnt/data` → `/mnt/user-data/outputs` → 当前目录。沙箱只读也不影响。
- 同一接口重复粘贴会**原地更新**该配置，不会堆一串重复项。
- 输出只有配置名、打码后的密钥和 `warnings`，不会回显密钥。

**本地已配置好时更省事**：在终端跑 `config share`，把打印出的一行 `uig1:...`（约 200 字符）发给在线 Agent，让它 `config paste` 即可，多配置也能一起带过去：

```bash
python scripts/imagegen.py config share            # 当前配置
python scripts/imagegen.py config share --all      # 全部配置
```

在终端（TTY）里运行会直接打印配置码；如果是在 Agent 窗口里运行，命令只会写 `imagegen-share.txt` 并返回路径——避免密钥出现在对话里。`--print` 可强制打印，`--out 文件` 可指定落点。

> 权衡说明：配置码 / 粘贴行里含明文密钥，发进对话就会留在记录里。介意的话走方式 C（变量或文件，密钥从不进消息）。用限额密钥、会话结束后轮换，是这条捷径的正确用法。

**方式 C：平台变量或便携文件（密钥不进对话）。**

环境变量（在平台设置里填）：

| 变量 | 必需 | 说明 |
|---|---|---|
| `UIG_API_KEY` | 是 | API 密钥 |
| `UIG_BASE_URL` | 否 | 接口链接，默认 `https://api.openai.com/v1` |
| `UIG_PROTOCOL` | 否 | `openai`（默认）或 `gemini` |
| `UIG_MODEL` | 否 | 默认模型 |

已保存的配置优先，环境变量只在没有任何配置时生效；单次强制用环境变量可加 `--profile env`。环境变量模式**不写盘**，报告里 `profile_source` 为 `env`。

便携文件：

1. 在本机（或任何配好过的地方）生成：

   ```bash
   python scripts/imagegen.py config export --with-key --out imagegen-config.json
   ```

   密钥只写进文件，**不会打印到对话里**；报告只有路径、配置名和 `contains_keys`。

2. 把 `imagegen-config.json` 上传到在线 Agent 的对话里。

3. 命令加 `--config-file` 使用：

   ```bash
   python <skill>/scripts/imagegen.py generate --prompt "..." \
     --config-file /mnt/data/imagegen-config.json
   ```

也可以手写最小文件：

```json
{"api_key":"sk-...","base_url":"https://api.openai.com/v1","protocol":"openai","model":"nano-banana-pro"}
```

细节：

- `--config-file` 对所有子命令有效（`generate` / `expand` / `config` / `serve-config`）。
- 不写 `--config-file` 时，技能会在上传目录（`/mnt/data`、`/mnt/user-data/uploads`、`~/Downloads`、当前目录、技能目录等）自动找 `imagegen-config.json` / `uig-config.json`；可用 `UIG_CONFIG_DIRS` 指定搜索目录。
- 文件可以是单个配置，也可以是 `config export` 的完整结构（多配置 + `active_profile`）；多配置时用 `--profile 名字` 切换，不需要写盘。
- 上传目录通常只读：读配置、出图都正常；`config use` / `config model` 这类要写盘的操作会给出明确提示，改用 `--profile` / `--model` 做单次覆盖即可。
- 回到本机后想合回本地库：`python scripts/imagegen.py config import imagegen-config.json`，密钥会重新加密存储。

配置存储在 `~/.config/universal-image-gen/profiles.json`，可用 `UNIVERSAL_IMAGE_GEN_CONFIG` 或 `--config-file` 覆盖。

## 使用

对话里直接说“画一只雨夜窗台上的橘猫”，Agent 会加载 `SKILL.md` 并执行：

```bash
python scripts/imagegen.py generate --prompt "..." --out ./imagegen-output
```

显式指定 Gemini 原生协议：

```bash
python scripts/imagegen.py generate --prompt "..." --protocol gemini --aspect 1:1
```

### 尺寸 / 比例 / 分辨率

**预设由模型名决定，不由协议决定。** 同一个 nano-banana-pro，无论用 Gemini 原生、grsai 任务接口还是 OpenAI 兼容网关访问，都是 1:1 + 4K（4096×4096），不会被当成 GPT 模型。协议只决定请求怎么发：像素风格发 `size=WxH`，档位风格发比例 + 分辨率档位。只有完全未知的模型名才用协议兜底选通用预设。

默认规则：**用户没提要求、也没有参考图 → 1:1 + 4K**；**没提要求但有参考图 → 匹配参考图比例或尺寸（官方数据匹配不上就取临近值）+ 4K**。不支持 4K 的模型会自动降到其官方最高档，并在 JSON 的 `layout.notes` 里说明。

- GPT 图像模型：1:1 + 4K 会解析为 `2880x2880`（官方 8,294,400 像素 / 3840 边长上限内最大的正方形）；16:9 为 `3840x2160`，9:16 为 `2160x3840`。
- Gemini Nano Banana：发送 `aspectRatio` + `imageSize`，4K 对应 `4096x4096`。
- 显式参数优先：`--size 4K --aspect 16:9`、`--size 3840x2160`、`--size 2K` 均可。

**grsai 网关注意**：grsai 的 OpenAI 兼容接口会静默忽略 nano-banana 的尺寸参数（实测无论传什么都返回约 1K）。当配置是 grsai 接口 + `nano-banana*` 模型时，技能会自动改走 grsai 原生异步任务接口，让 4K 真正生效。你的配置不用改，报告的 JSON 会显示 `protocol: "grsai"`、`configured_protocol: "openai"`、`routed: true`。GPT 模型和其他网关不受影响。

完整官方数据与来源见 [references/model-presets.md](references/model-presets.md)。

图生图 / 局部重绘（无内置编辑器，需提供原图与同尺寸蒙版）：

```bash
python scripts/imagegen.py generate \
  --image ./source.png --mask ./mask.png \
  --prompt "把白色区域改成玻璃温室" --out ./out
```

扩图（outpaint，按模型官方尺寸出画布）：

```bash
python scripts/imagegen.py expand \
  --image ./source.png --aspect 16:9 --size 4K --pad 0.15 \
  --prompt "向四周自然扩展场景" --out ./out
```

- 输出画布取所选模型的官方尺寸（如 nano-banana-pro 16:9 + 4K = `4096x2304`）。
- **原图超过官方画布时先等比缩小**：例如 `4096x4096` 原图扩成 16:9，会先缩到约 `1614x1614` 居中放入 `4096x2304` 画布，再扩展四周。
- 原图未超过官方画布时保持原尺寸置中，不放大、不缩小。
- `--pad` 是每边扩图边距占画布的比例（默认 `0.15` = 15%，范围 0~0.5）。
- 蒙版按协议自动生成：OpenAI 透明区=重绘，Gemini/grsai 白色区=重绘。
- 报告的 `outpaint` 字段含 `original_size` / `canvas_size` / `placed_size` / `scale` / `downscaled` 等，可核对实际几何。
- 仅 `expand` 命令需要 Pillow：`pip install Pillow`。

配置管理：

```bash
python scripts/imagegen.py config list
python scripts/imagegen.py config use NAME
python scripts/imagegen.py config model NAME MODEL
python scripts/imagegen.py config remove NAME
python scripts/imagegen.py config export --with-key --out imagegen-config.json  # 供在线 Agent 上传
python scripts/imagegen.py config import imagegen-config.json                  # 合回本地并重新加密
python scripts/imagegen.py config share                                       # 一行配置码，发到对话里粘贴
python scripts/imagegen.py config paste                                       # 读取粘贴内容并完成配置
```

所有 `config` 子命令都支持 `--config-file <文件>`，可以在不改动本地配置的情况下查看/使用上传来的配置。

自检（mock 各协议，不需要真实密钥或网络）覆盖 18 项：密钥加密存取、多配置切换、两协议生成与字节保真、官方预设匹配、grsai 自动路由、图生图/局部重绘、扩图（含超大原图缩小）、配置台自行结束与退出后仍可切换、环境变量兜底、便携配置文件（自动发现 / `--config-file` / 只读可用）、导出含密钥配置但不回显、一行粘贴（含裸密钥轮换与配置码往返）、平台注入密钥时零配置出图。

```bash
python scripts/selftest.py
```

## 输出目录

| 文件 | 说明 |
|---|---|
| `image.png` | 原图，上游字节原样写入，未重编码 |
| `preview.md` | Markdown 图片链接，供支持内联预览的 Agent 使用 |

## 文档

- [SKILL.md](SKILL.md) — Agent 行为指令
- [references/protocols.md](references/protocols.md) — 两种协议细节
- [references/configuration.md](references/configuration.md) — 配置与密钥存储
- [references/editing.md](references/editing.md) — 编辑、蒙版约定与扩图几何规则
- [references/model-presets.md](references/model-presets.md) — GPT / Nano Banana 官方尺寸、比例、分辨率数据
- [references/installation.md](references/installation.md) — 各主流 Agent 便捷安装命令

## License

MIT
