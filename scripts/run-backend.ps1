$ErrorActionPreference = 'Stop'
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$backendDirectory = Join-Path $repositoryRoot 'backend'
$pythonExecutable = Join-Path $repositoryRoot '.venv\Scripts\python.exe'
$keyPath = Join-Path $repositoryRoot '.runtime\chatgpt-runtime-key'
if (-not (Test-Path -LiteralPath $pythonExecutable)) { throw 'Python environment missing. Run scripts\build-and-run.ps1 first.' }
if (-not (Test-Path -LiteralPath $keyPath)) { throw 'Runtime key missing. Run scripts\build-and-run.ps1 first.' }
$env:CHL_CHATGPT_RUNTIME_KEY = (Get-Content -LiteralPath $keyPath -Raw).Trim()
$env:CHL_CHATGPT_RUNTIME_URL = 'http://127.0.0.1:8765'
Set-Location $backendDirectory
& $pythonExecutable -m uvicorn app.main:app --host 127.0.0.1 --port 8000
if ($LASTEXITCODE -ne 0) { throw 'The league backend stopped with an error.' }
