# 知己 Zhiji installer (Windows PowerShell)
# Messages are in English to avoid console encoding issues; the app itself prints Chinese via UTF-8.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function AskYes($msg) { $a = Read-Host "$msg [Y/n]"; return ($a -eq "" -or $a -match "^[Yy]") }

Step "1/5 Python environment"
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "uv (Python environment manager, https://docs.astral.sh/uv/) is required."
    if (AskYes "Install uv now?") {
        powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
        $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
    } else { Write-Host "Please install uv and run this script again."; exit 1 }
}
uv sync --all-extras --quiet

Step "2/5 Configuration (LLM + API key + notes folder)"
if (Test-Path config.toml) {
    if (AskYes "config.toml exists. Reconfigure?") { uv run zhiji setup }
} else {
    Write-Host "You can try the bundled demo data first (no API key needed, runs fully locally). Run 'uv run zhiji setup' anytime to use your own notes."
    if (-not (AskYes "Use the demo data for now? (n = configure your own model and notes now)")) { uv run zhiji setup }
}

Step "3/5 Local models"
uv run zhiji install-models

Step "4/5 Index your notes"
uv run zhiji index

Step "5/5 Self-check"
uv run zhiji doctor

Write-Host "`nDone. Double-click chat.bat (chat page) or workbench.bat (workbench window)." -ForegroundColor Green
