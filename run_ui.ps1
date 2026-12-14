# Launch the Talent Market Scout Streamlit UI
#
# Usage (PowerShell):
#   .\run_ui.ps1
#
# Prerequisites:
#   - Virtual environment at .venv
#   - Streamlit installed (pip install streamlit)
#   - GEMINI_API_KEY configured in .env
#
# The app starts on http://localhost:8501

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Push-Location $scriptDir

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Error "Virtual environment not found at .venv. Run: python -m venv .venv && pip install -e ."
    exit 1
}

Write-Host "Starting Talent Market Scout UI..." -ForegroundColor Cyan
Write-Host "Open your browser to: http://localhost:8501" -ForegroundColor Cyan
Write-Host "Press Ctrl+C to stop." -ForegroundColor Gray

.venv\Scripts\python.exe -m streamlit run app/ui/main.py

Pop-Location
