# Configure local PostgreSQL 18 for Vali-Mail (Windows)
# Usage:
#   .\scripts\setup_local_postgres.ps1
#   .\scripts\setup_local_postgres.ps1 -PostgresPassword "your_postgres_password"

param(
    [string]$PostgresPassword = "",
    [string]$DbHost = "localhost",
    [int]$Port = 5432,
    [string]$AdminUser = "postgres",
    [string]$AppUser = "vali_mail",
    [string]$AppPassword = "vali_mail_dev",
    [string]$AppDb = "vali_mail"
)

$ErrorActionPreference = "Stop"
$Psql = "C:\Program Files\PostgreSQL\18\bin\psql.exe"

if (-not (Test-Path $Psql)) {
    Write-Error "psql not found at $Psql. Edit this script if your Postgres path differs."
}

Set-Location (Split-Path $PSScriptRoot -Parent)

if ([string]::IsNullOrWhiteSpace($PostgresPassword)) {
    $secure = Read-Host "Enter password for PostgreSQL user '$AdminUser'" -AsSecureString
    $PostgresPassword = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    )
}

$env:PGPASSWORD = $PostgresPassword

Write-Host ">> Checking admin connection..."
& $Psql -h $DbHost -p $Port -U $AdminUser -d postgres -v ON_ERROR_STOP=1 -c "SELECT current_user, version();" | Out-Host

Write-Host ">> Ensuring role '$AppUser' exists..."
$roleSql = @"
DO `$`$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$AppUser') THEN
    CREATE ROLE $AppUser LOGIN PASSWORD '$AppPassword';
  ELSE
    ALTER ROLE $AppUser WITH LOGIN PASSWORD '$AppPassword';
  END IF;
END
`$`$;
"@
& $Psql -h $DbHost -p $Port -U $AdminUser -d postgres -v ON_ERROR_STOP=1 -c $roleSql | Out-Host

Write-Host ">> Ensuring database '$AppDb' exists..."
$dbExists = & $Psql -h $DbHost -p $Port -U $AdminUser -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$AppDb'"
if ($dbExists -ne "1") {
    & $Psql -h $DbHost -p $Port -U $AdminUser -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $AppDb OWNER $AppUser;" | Out-Host
} else {
    Write-Host "   Database already exists."
    & $Psql -h $DbHost -p $Port -U $AdminUser -d postgres -v ON_ERROR_STOP=1 -c "ALTER DATABASE $AppDb OWNER TO $AppUser;" | Out-Host
}

Write-Host ">> Granting privileges + extensions..."
& $Psql -h $DbHost -p $Port -U $AdminUser -d $AppDb -v ON_ERROR_STOP=1 -c @"
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
GRANT ALL ON SCHEMA public TO $AppUser;
ALTER SCHEMA public OWNER TO $AppUser;
GRANT ALL PRIVILEGES ON DATABASE $AppDb TO $AppUser;
"@ | Out-Host

# Write / update .env
$envPath = Join-Path (Get-Location) ".env"
$examplePath = Join-Path (Get-Location) ".env.example"
$dbUrl = "postgresql+psycopg://${AppUser}:${AppPassword}@${DbHost}:${Port}/${AppDb}"

if (-not (Test-Path $envPath)) {
    if (Test-Path $examplePath) {
        Copy-Item $examplePath $envPath
    } else {
        New-Item -Path $envPath -ItemType File | Out-Null
    }
}

$content = Get-Content $envPath -Raw
if ($content -match "(?m)^DATABASE_URL=.*$") {
    $content = [regex]::Replace($content, "(?m)^DATABASE_URL=.*$", "DATABASE_URL=$dbUrl")
} else {
    $content = "DATABASE_URL=$dbUrl`r`n" + $content
}
if ($content -match "(?m)^AUTO_CREATE_SCHEMA=.*$") {
    $content = [regex]::Replace($content, "(?m)^AUTO_CREATE_SCHEMA=.*$", "AUTO_CREATE_SCHEMA=false")
} else {
    $content += "`r`nAUTO_CREATE_SCHEMA=false`r`n"
}
Set-Content -Path $envPath -Value $content -NoNewline
Write-Host ">> Updated $envPath"

# Activate venv + migrate
if (-not (Test-Path ".\.venv\Scripts\Activate.ps1")) {
    Write-Host ">> Creating Python venv..."
    python -m venv .venv
}
.\.venv\Scripts\Activate.ps1
python -m pip install -q -r requirements.txt
Write-Host ">> Running Alembic migrations..."
python -m alembic upgrade head
python -m alembic current

Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "Done. Local PostgreSQL is configured for Vali-Mail."
Write-Host "  Database : $AppDb"
Write-Host "  User     : $AppUser"
Write-Host "  URL      : $dbUrl"
Write-Host ""
Write-Host "Start API:"
Write-Host "  python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
Write-Host "Then open http://localhost:8000/health"
