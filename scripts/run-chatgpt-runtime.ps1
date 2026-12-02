$ErrorActionPreference = 'Stop'
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$keyPath = Join-Path $repositoryRoot '.runtime\chatgpt-runtime-key'
$modulePath = Join-Path $repositoryRoot '.runtime\sign-in-with-chatgpt-devkit\packages\local\dist\index.js'
if (-not (Test-Path -LiteralPath $keyPath)) { throw 'Runtime key missing. Run scripts\build-and-run.ps1 first.' }
if (-not (Test-Path -LiteralPath $modulePath)) { throw 'ChatGPT SDK missing. Run scripts\build-and-run.ps1 first.' }
$env:CHL_RUNTIME_KEY = (Get-Content -LiteralPath $keyPath -Raw).Trim()
$env:SIWC_LOCAL_MODULE = $modulePath
Set-Location $repositoryRoot
& node chatgpt-runtime/server.mjs
if ($LASTEXITCODE -ne 0) { throw 'The local ChatGPT runtime stopped with an error.' }
