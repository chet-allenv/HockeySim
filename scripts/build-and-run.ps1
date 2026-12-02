param([switch]$SkipBrowser)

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

if ($env:OS -ne 'Windows_NT') { throw 'This launcher uses Windows DPAPI and requires Windows.' }
$nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
$gitCommand = Get-Command git.exe -ErrorAction SilentlyContinue
if (-not $nodeCommand -or -not $npmCommand -or -not $gitCommand) { throw 'Install Node.js 22.12+, npm, and Git, then open a new PowerShell window.' }
$nodeVersionText = (& node --version).Trim().TrimStart('v')
if ([version]$nodeVersionText -lt [version]'22.12.0') { throw "Node.js 22.12+ is required; found v$nodeVersionText." }

New-Item -ItemType Directory -Force -Path $runtimeDirectory | Out-Null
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

if (-not (Test-Path -LiteralPath $keyPath)) {
    $keyBytes = New-Object byte[] 32
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($keyBytes) } finally { $random.Dispose() }
    $key = [Convert]::ToBase64String($keyBytes)
    [System.IO.File]::WriteAllText($keyPath, $key, [System.Text.Encoding]::ASCII)
    Remove-Variable key, keyBytes
}

Assert-PortAvailable 8765
Assert-PortAvailable 8000
Invoke-Checked $pythonExecutable @('-m', 'alembic', 'upgrade', 'head') (Join-Path $repositoryRoot 'backend') 'Database migration failed.'

$runtimeLauncher = Join-Path $PSScriptRoot 'run-chatgpt-runtime.ps1'
$backendLauncher = Join-Path $PSScriptRoot 'run-backend.ps1'
$powershellExe = Join-Path $PSHOME 'powershell.exe'
if (-not (Test-Path -LiteralPath $powershellExe)) { $powershellExe = 'powershell.exe' }
$runtimeArguments = '-NoExit -ExecutionPolicy Bypass -File "{0}"' -f $runtimeLauncher
$backendArguments = '-NoExit -ExecutionPolicy Bypass -File "{0}"' -f $backendLauncher
Start-Process -FilePath $powershellExe -ArgumentList $runtimeArguments -WorkingDirectory $repositoryRoot | Out-Null
Start-Process -FilePath $powershellExe -ArgumentList $backendArguments -WorkingDirectory $repositoryRoot | Out-Null
Write-Host 'ChatGPT runtime and hockey league backend are starting in two PowerShell windows.'
Write-Host 'The first run also installs/builds the official local ChatGPT SDK; this can take a few minutes.'
Write-Host 'League UI: http://127.0.0.1:8000'
Write-Host 'Go to Scouting & stories and choose Continue with ChatGPT to connect your account.'
Write-Host 'Close the two service windows to stop the runtime and backend.'
$backendReady = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try {
        $null = Invoke-WebRequest -Uri 'http://127.0.0.1:8000' -UseBasicParsing -TimeoutSec 2
        $backendReady = $true
        break
    } catch { Start-Sleep -Seconds 1 }
}
if (-not $backendReady) { Write-Warning 'The backend did not answer yet. Check the backend PowerShell window for an error.' }
if (-not $SkipBrowser) { Start-Process 'http://127.0.0.1:8000' }
