#!/usr/bin/env bash
# Install universal-image-gen into every mainstream agent's skills directory.
# Usage: bash install.sh [--project /path/to/project] [--copy]
set -u

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NAME="universal-image-gen"
PROJECT=""
MODE="link"
while [ $# -gt 0 ]; do
  case "$1" in
    --project) PROJECT="$2"; shift 2 ;;
    --copy) MODE="copy"; shift ;;
    *) echo "Unknown argument: $1" >&2; shift ;;
  esac
done

install_one() {
  local label="$1" dir="$2"
  mkdir -p "$dir" || { echo "skip  $label (cannot create $dir)"; return; }
  local target="$dir/$NAME"
  if [ -e "$target" ] || [ -L "$target" ]; then
    echo "exists $label -> $target"
    return
  fi
  if [ "$MODE" = "link" ] && ln -s "$SRC" "$target" 2>/dev/null; then
    echo "linked $label -> $target"
  elif cp -R "$SRC" "$target" 2>/dev/null; then
    echo "copied $label -> $target"
  else
    echo "FAIL  $label -> $target" >&2
  fi
}

install_one "Claude Code"      "$HOME/.claude/skills"
install_one "Codex CLI"        "$HOME/.codex/skills"
install_one "Gemini CLI"       "$HOME/.gemini/skills"
install_one "WorkBuddy"        "$HOME/.workbuddy/skills"
install_one "OpenClaw"         "$HOME/.openclaw/skills"
install_one "Amp"              "$HOME/.config/amp/skills"
install_one "DeepSeek Harness" "$HOME/.dsh/skills"
install_one "DeepSeek TUI"     "$HOME/.deepseek/skills"
install_one "Shared (.agents)" "$HOME/.agents/skills"

if [ -n "$PROJECT" ]; then
  install_one "Cursor (project)"  "$PROJECT/.cursor/skills"
  install_one "Codex (project)"   "$PROJECT/.codex/skills"
  install_one "DSH (project)"     "$PROJECT/.dsh/skills"
  install_one "Shared (project)"  "$PROJECT/.agents/skills"
fi

echo ""
echo "Done. Restart the agent so it re-scans its skills directory."
echo "Verify with: python \"$SRC/scripts/selftest.py\""
