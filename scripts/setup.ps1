# One-command setup. Run from the repo root:  .\scripts\setup.ps1
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

function Assert-Ok($step) {
    if ($LASTEXITCODE -ne 0) { throw "Setup failed at: $step" }
}

if (-not (Test-Path .venv)) { python -m venv .venv; Assert-Ok 'create venv' }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip; Assert-Ok 'upgrade pip'
& .\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev]"; Assert-Ok 'install backend'

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host 'Created .env from .env.example. Add your API keys to it.'
}

Push-Location frontend
try { npm ci; Assert-Ok 'install frontend' } finally { Pop-Location }

Write-Host 'Setup complete. See README.md for how to run.'
