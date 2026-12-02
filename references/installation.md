# 跨 Agent 安装指南

仓库根目录就是 skill 目录：`SKILL.md` 直接位于根目录，`name: universal-image-gen` 与目录名一致。仓库里没有多套一层的外壳目录，因此可以直接被所有支持 Agent Skills 的宿主发现。

## 方式一：npx 一条命令（推荐，跨 Agent 通用）

前置：Node.js 18+。安装器会自动识别本机已安装的 Agent 并写入对应目录。

```bash
# 装到全部已检测到的 Agent（用户级，全局可用）
npx skills add HanaJhon/universal-image-gen-skill -g -y

# 只装到指定 Agent（-a 可重复）
npx skills add HanaJhon/universal-image-gen-skill -g -y \
  -a claude-code -a codex -a cursor -a gemini-cli

# 项目级安装（去掉 -g，写入当前项目的 skills 目录）
npx skills add HanaJhon/universal-image-gen-skill -y

# 先看仓库里有哪些 skill，不安装
npx skills add HanaJhon/universal-image-gen-skill --list

# 查看已安装
npx skills list
```

本仓库根目录直接包含 `SKILL.md`，会被识别为单个 skill，通常**不需要** `--skill universal-image-gen`；若你的安装器版本要求显式指定，加上该参数即可。

常见的 `-a` 标识符：`claude-code`、`codex`、`cursor`、`gemini-cli`。不同版本对 Agent 的命名可能略有差异；如果某个 `-a` 不被识别，去掉 `-a` 进入交互模式选择，或直接用下面的手动方式。

## 方式二：仓库自带一键脚本（不依赖 Node）

```bash
# macOS / Linux / Git Bash
bash install.sh
bash install.sh --project /path/to/project   # 额外装到项目级目录
bash install.sh --copy                       # 强制复制而不是符号链接

# Windows PowerShell
powershell -ExecutionPolicy Bypass -File install.ps1
powershell -ExecutionPolicy Bypass -File install.ps1 -Project C:\path\to\project
powershell -ExecutionPolicy Bypass -File install.ps1 -Link   # 用符号链接（需管理员/开发者模式）
```

脚本会安装到：Claude Code、Codex CLI、Gemini CLI、WorkBuddy、OpenClaw、Amp、DeepSeek Harness、DeepSeek TUI，以及共用的 `~/.agents/skills`。已存在的目录会跳过，不会覆盖你的改动。

## 方式三：按 Agent 手动安装（最可控）

macOS / Linux / Git Bash：

```bash
git clone https://github.com/HanaJhon/universal-image-gen-skill.git ~/.workbuddy/skills/universal-image-gen     # WorkBuddy
git clone https://github.com/HanaJhon/universal-image-gen-skill.git ~/.claude/skills/universal-image-gen        # Claude Code
git clone https://github.com/HanaJhon/universal-image-gen-skill.git ~/.codex/skills/universal-image-gen         # OpenAI Codex CLI
git clone https://github.com/HanaJhon/universal-image-gen-skill.git ~/.gemini/skills/universal-image-gen        # Gemini CLI
git clone https://github.com/HanaJhon/universal-image-gen-skill.git ~/.openclaw/skills/universal-image-gen      # OpenClaw
git clone https://github.com/HanaJhon/universal-image-gen-skill.git ~/.config/amp/skills/universal-image-gen    # Amp
git clone https://github.com/HanaJhon/universal-image-gen-skill.git ~/.dsh/skills/universal-image-gen           # DeepSeek Harness
git clone https://github.com/HanaJhon/universal-image-gen-skill.git ~/.deepseek/skills/universal-image-gen      # DeepSeek TUI
git clone https://github.com/HanaJhon/universal-image-gen-skill.git ~/.agents/skills/universal-image-gen        # Codex/OpenCode/DSH 共用
```

项目级（只对该项目生效）：

```bash
git clone https://github.com/HanaJhon/universal-image-gen-skill.git .cursor/skills/universal-image-gen   # Cursor
git clone https://github.com/HanaJhon/universal-image-gen-skill.git .codex/skills/universal-image-gen    # Codex
git clone https://github.com/HanaJhon/universal-image-gen-skill.git .dsh/skills/universal-image-gen      # DeepSeek Harness
git clone https://github.com/HanaJhon/universal-image-gen-skill.git .agents/skills/universal-image-gen   # 多 Agent 共用
```

Windows PowerShell（把 `~` 换成 `$env:USERPROFILE`，路径用反斜杠）：

```powershell
git clone https://github.com/HanaJhon/universal-image-gen-skill.git "$env:USERPROFILE\.workbuddy\skills\universal-image-gen"
git clone https://github.com/HanaJhon/universal-image-gen-skill.git "$env:USERPROFILE\.claude\skills\universal-image-gen"
git clone https://github.com/HanaJhon/universal-image-gen-skill.git "$env:USERPROFILE\.codex\skills\universal-image-gen"
git clone https://github.com/HanaJhon/universal-image-gen-skill.git "$env:USERPROFILE\.dsh\skills\universal-image-gen"
git clone https://github.com/HanaJhon/universal-image-gen-skill.git "$env:USERPROFILE\.agents\skills\universal-image-gen"
```

CMD 中用 `%USERPROFILE%` 代替 `$env:USERPROFILE`。

> 若目标目录已存在，`git clone` 会失败。先重命名/移走旧目录，或改用 `install.sh` / `install.ps1`（会跳过已存在项）。

## WorkBuddy 对话内安装

在 WorkBuddy 对话里直接说：

> 帮我安装 HanaJhon/universal-image-gen-skill 这个 skill

它会执行安装命令。也可以把仓库 Release 的 ZIP 从左侧 Skills 界面上传安装。

## DeepSeek Harness 说明

DSH 只扫描一层目录，**不支持** `skills/分类/名字/SKILL.md` 这种嵌套结构。本仓库根目录直接包含 `SKILL.md`，放进 `.dsh/skills/universal-image-gen` 或 `.agents/skills/universal-image-gen` 即可被识别。同名 skill 按目录优先级生效：项目 `.dsh/skills` > 项目 `.agents/skills` > `~/.dsh/skills` > `~/.agents/skills`。

## 云端 / 网页版 Agent（无法访问本机文件）

这类环境不需要改技能内部文件，配置按平台能力二选一：

- 平台能设密钥/环境变量：填 `UIG_API_KEY`、`UIG_BASE_URL`、`UIG_PROTOCOL`、`UIG_MODEL`。
- 平台只能上传附件：在本地执行 `python scripts/imagegen.py config export --with-key --out imagegen-config.json`，把生成的文件上传进对话，之后每条命令加 `--config-file <文件路径>`。

两者都不支持的环境（既不能设变量，也不能传文件）无法运行本技能。详见 [configuration.md](configuration.md) 的 “Hosted / web agents”。

## 安装后验证

重启 Agent，让它重新扫描 skills 目录，然后：

```bash
python <skill目录>/scripts/selftest.py
python <skill目录>/scripts/imagegen.py config list
```

自检不需要真实密钥或网络；`config list` 应能正常返回配置路径（初始为空是正常的，接着运行配置引导即可）。
