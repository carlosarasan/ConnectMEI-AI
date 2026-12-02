# ConnectMEI AI - instala (na primeira vez), prepara o banco e sobe o servidor em http://localhost:8000
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv")) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -q -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate -v 0
if ($args -contains "--reset" -or -not (Test-Path "db.sqlite3.seeded")) {
    .\.venv\Scripts\python.exe manage.py seed_demo
    New-Item -ItemType File -Force "db.sqlite3.seeded" | Out-Null
}
Write-Host "Abra http://localhost:8000  (Ctrl+C para parar)"
.\.venv\Scripts\python.exe manage.py runserver 8000
