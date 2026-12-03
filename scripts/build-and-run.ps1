param([switch]$SkipBrowser, [switch]$EnableChatGPT, [switch]$SourceFirst)

$ErrorActionPreference = 'Stop'
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$runtimeDirectory = Join-Path $repositoryRoot '.runtime'
$devkitDirectory = Join-Path $runtimeDirectory 'sign-in-with-chatgpt-devkit'
$keyPath = Join-Path $runtimeDirectory 'chatgpt-runtime-key'
$venvDirectory = Join-Path $repositoryRoot '.venv'
$pythonExecutable = Join-Path $venvDirectory 'Scripts\python.exe'
$frontendDirectory = Join-Path $repositoryRoot 'frontend'
$devkitModule = Join-Path $devkitDirectory 'packages\local\dist\index.js'

function Invoke-Checked([string]$Program, [string[]]$Arguments, [string]$WorkingDirectory, [string]$FailureMessage) {
    Push-Location $WorkingDirectory
    try {
        & $Program @Arguments
        if ($LASTEXITCODE -ne 0) { throw $FailureMessage }
    } finally { Pop-Location }
}

function Assert-PortAvailable([int]$Port) {
    $listener = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
    if ($listener) { throw "Port $Port is already in use. Close the existing service window, then run this script again." }
}

if ($env:OS -ne 'Windows_NT') { throw 'This launcher targets Windows; use the documented Python/Node commands on other systems.' }
$nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
$gitCommand = Get-Command git.exe -ErrorAction SilentlyContinue
if (-not $nodeCommand -or -not $npmCommand -or ($EnableChatGPT -and -not $gitCommand)) { throw 'Install Node.js 22.12+ and npm; Git is also required when EnableChatGPT is selected.' }
$nodeVersionText = (& node --version).Trim().TrimStart('v')
if ([version]$nodeVersionText -lt [version]'22.12.0') { throw "Node.js 22.12+ is required; found v$nodeVersionText." }

New-Item -ItemType Directory -Force -Path $runtimeDirectory | Out-Null
if ($EnableChatGPT) {
if (-not (Test-Path -LiteralPath (Join-Path $devkitDirectory 'package.json'))) {
    if (Test-Path -LiteralPath $devkitDirectory) { throw "The DevKit folder exists but is incomplete: $devkitDirectory. Remove that folder and rerun this script." }
    Invoke-Checked 'git.exe' @('clone', '--depth', '1', 'https://github.com/openai/sign-in-with-chatgpt-devkit.git', $devkitDirectory) $repositoryRoot 'Could not download the official Sign in with ChatGPT DevKit.'
}
if (-not (Test-Path -LiteralPath (Join-Path $devkitDirectory 'node_modules'))) {
    Invoke-Checked 'npm.cmd' @('ci') $devkitDirectory 'Could not install the ChatGPT DevKit dependencies.'
}
if (-not (Test-Path -LiteralPath $devkitModule)) {
    Invoke-Checked 'npm.cmd' @('run', 'build', '--workspace', '@siwc/local') $devkitDirectory 'Could not build the local ChatGPT SDK.'
}

}

if (-not (Test-Path -LiteralPath $pythonExecutable)) {
    $pythonLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pythonLauncher) {
        & py.exe -3 -m venv $venvDirectory
    } else {
        $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
        if (-not $pythonCommand) { throw 'Install Python 3.12 or newer, then rerun this script.' }
        & python.exe -m venv $venvDirectory
    }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $pythonExecutable)) { throw 'Could not create the project Python environment.' }
}
$pythonVersion = & $pythonExecutable -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
if ([version]$pythonVersion -lt [version]'3.12.0') { throw "Python 3.12+ is required; the project environment uses $pythonVersion." }
& $pythonExecutable -m pip show crossover-hockey-league *> $null
if ($LASTEXITCODE -ne 0) {
    Invoke-Checked $pythonExecutable @('-m', 'pip', 'install', '-e', '.\backend[dev]') $repositoryRoot 'Could not install the backend dependencies.'
}
if (-not (Test-Path -LiteralPath (Join-Path $frontendDirectory 'node_modules'))) {
    Invoke-Checked 'npm.cmd' @('ci') $frontendDirectory 'Could not install the frontend dependencies.'
}
Invoke-Checked 'npm.cmd' @('run', 'build') $frontendDirectory 'The frontend build failed.'

if ($EnableChatGPT -and -not (Test-Path -LiteralPath $keyPath)) {
    $keyBytes = New-Object byte[] 32
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($keyBytes) } finally { $random.Dispose() }
    $key = [Convert]::ToBase64String($keyBytes)
    [System.IO.File]::WriteAllText($keyPath, $key, [System.Text.Encoding]::ASCII)
    Remove-Variable key, keyBytes
}

if ($EnableChatGPT) { Assert-PortAvailable 8765 }
Assert-PortAvailable 8000
$migrationArguments = @((Join-Path $PSScriptRoot 'run_backend.py'), '--migrate-only')
if ($SourceFirst) { $migrationArguments += '--source-first' }
Invoke-Checked $pythonExecutable $migrationArguments (Join-Path $repositoryRoot 'backend') 'Database migration failed; inspect the recorded backup and error.'

$runtimeLauncher = Join-Path $PSScriptRoot 'run-chatgpt-runtime.ps1'
$backendLauncher = Join-Path $PSScriptRoot 'run-backend.ps1'
$powershellExe = Join-Path $PSHOME 'powershell.exe'
if (-not (Test-Path -LiteralPath $powershellExe)) { $powershellExe = 'powershell.exe' }
$runtimeArguments = '-ExecutionPolicy Bypass -File "{0}"' -f $runtimeLauncher
$backendArguments = '-ExecutionPolicy Bypass -File "{0}"' -f $backendLauncher
if ($EnableChatGPT) { $backendArguments += ' -EnableChatGPT' }
if ($SourceFirst) { $backendArguments += ' -SourceFirst' }
$receipts = @()
if ($EnableChatGPT) {
    $priorBridgeKey = $env:CHL_RUNTIME_KEY
    $priorDevkitModule = $env:SIWC_LOCAL_MODULE
    try {
        $env:CHL_RUNTIME_KEY = (Get-Content -LiteralPath $keyPath -Raw).Trim()
        $env:SIWC_LOCAL_MODULE = $devkitModule
        $runtimeProcess = Start-Process -FilePath $nodeCommand.Source -ArgumentList @('chatgpt-runtime/server.mjs') -WorkingDirectory $repositoryRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtimeDirectory 'chatgpt-runtime.log') -RedirectStandardError (Join-Path $runtimeDirectory 'chatgpt-runtime-error.log') -PassThru
        $receipts += @{ id = $runtimeProcess.Id; started = $runtimeProcess.StartTime.ToUniversalTime().ToString('o'); name = $runtimeProcess.ProcessName; tree = $false }
    } finally {
        $env:CHL_RUNTIME_KEY = $priorBridgeKey
        $env:SIWC_LOCAL_MODULE = $priorDevkitModule
    }
}
$backendProcess = Start-Process -FilePath $powershellExe -ArgumentList $backendArguments -WorkingDirectory $repositoryRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtimeDirectory 'backend.log') -RedirectStandardError (Join-Path $runtimeDirectory 'backend-error.log') -PassThru
$receipts += @{ id = $backendProcess.Id; started = $backendProcess.StartTime.ToUniversalTime().ToString('o'); name = $backendProcess.ProcessName; tree = $true }
$receipts | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtimeDirectory 'service-processes.json') -Encoding UTF8
Write-Host 'The local backend is starting in the background. Logs are under .runtime.'
if ($EnableChatGPT) { Write-Host 'The optional ChatGPT bridge is enabled. Connect in Scouting & stories when desired.' }
Write-Host 'League UI: http://127.0.0.1:8000'
Write-Host 'Stop services with scripts\stop-services.ps1.'
$backendReady = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try {
        $null = Invoke-WebRequest -Uri 'http://127.0.0.1:8000' -UseBasicParsing -TimeoutSec 2
        $backendReady = $true
        break
    } catch { Start-Sleep -Seconds 1 }
}
if (-not $backendReady) { Write-Warning 'The backend did not answer yet. Check .runtime/backend-error.log for the reported error.' }
if (-not $SkipBrowser) { Start-Process 'http://127.0.0.1:8000' }
