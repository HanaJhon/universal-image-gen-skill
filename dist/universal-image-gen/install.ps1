# Install universal-image-gen into mainstream agent skills directories on Windows.
# Usage: powershell -ExecutionPolicy Bypass -File install.ps1 [-Project <path>] [-Link]
param(
  [string]$Project = "",
  [switch]$Link
)

$ErrorActionPreference = "Continue"
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
$Name = "universal-image-gen"
$HomeDir = $env:USERPROFILE

function Install-One {
  param([string]$Label, [string]$Dir)
  try {
    New-Item -ItemType Directory -Force -Path $Dir | Out-Null
    $Target = Join-Path $Dir $Name
    if (Test-Path $Target) {
      Write-Output "exists $Label -> $Target"
      return
    }
    if ($Link) {
      New-Item -ItemType SymbolicLink -Path $Target -Target $Src -ErrorAction Stop | Out-Null
      Write-Output "linked $Label -> $Target"
    } else {
      Copy-Item -Recurse -Force -Path $Src -Destination $Target -ErrorAction Stop
      Write-Output "copied $Label -> $Target"
    }
  } catch {
    Write-Output "FAIL  $Label -> $Dir : $($_.Exception.Message)"
  }
}

Install-One "Claude Code"      (Join-Path $HomeDir ".claude\skills")
Install-One "Codex CLI"        (Join-Path $HomeDir ".codex\skills")
Install-One "Gemini CLI"       (Join-Path $HomeDir ".gemini\skills")
Install-One "WorkBuddy"        (Join-Path $HomeDir ".workbuddy\skills")
Install-One "OpenClaw"         (Join-Path $HomeDir ".openclaw\skills")
Install-One "Amp"              (Join-Path $HomeDir ".config\amp\skills")
Install-One "DeepSeek Harness" (Join-Path $HomeDir ".dsh\skills")
Install-One "DeepSeek TUI"     (Join-Path $HomeDir ".deepseek\skills")
Install-One "Shared"           (Join-Path $HomeDir ".agents\skills")

if ($Project) {
  Install-One "Cursor (project)" (Join-Path $Project ".cursor\skills")
  Install-One "Codex (project)"  (Join-Path $Project ".codex\skills")
  Install-One "DSH (project)"    (Join-Path $Project ".dsh\skills")
  Install-One "Shared (project)" (Join-Path $Project ".agents\skills")
}

Write-Output ""
Write-Output "Done. Restart the agent so it re-scans its skills directory."
Write-Output "Verify with: python `"$Src\scripts\selftest.py`""
