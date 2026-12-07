# Run from the project root in PowerShell:  .\scripts\setup_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location "$PSScriptRoot\..\backend"
if (-not (Test-Path ".venv")) { py -3.10 -m venv .venv }   # falls back: use `python -m venv .venv` if py launcher lacks 3.10
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path ".env")) { Copy-Item .env.example .env; Write-Host "Created backend\.env - EDIT IT (SECRET_KEY, DATABASE_URL) before continuing." }
Set-Location "..\frontend"
npm install
Write-Host "Done. Next steps are in README.md (PostgreSQL, Redis, Ollama models, alembic upgrade head)."
