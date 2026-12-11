# Starts the backend and the frontend in their own windows, then opens the app.
# Run from anywhere:  .\scripts\start.ps1   (runs setup first if it has not been done)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path .venv) -or -not (Test-Path frontend\node_modules)) { & .\scripts\setup.ps1 }

Start-Process powershell -WorkingDirectory $root -ArgumentList '-NoExit', '-Command', '.\.venv\Scripts\python.exe -m uvicorn sandbox.api.app:app --port 8000'
Start-Process powershell -WorkingDirectory (Join-Path $root frontend) -ArgumentList '-NoExit', '-Command', 'npm run dev'

Start-Sleep 5
Start-Process 'http://localhost:5173'
Write-Host 'PreWorks is starting. To stop, close the two new windows.'
