# Apply Alembic migrations against DATABASE_URL from backend/.env
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Test-Path .\.venv\Scripts\Activate.ps1)) {
    Write-Host "Create venv first: python -m venv .venv && .\.venv\Scripts\Activate.ps1 && pip install -r requirements.txt"
    exit 1
}

.\.venv\Scripts\Activate.ps1
python -m alembic upgrade head
Write-Host "Migrations applied (alembic upgrade head)."
