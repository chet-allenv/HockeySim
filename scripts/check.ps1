$ErrorActionPreference = 'Stop'
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$pythonExecutable = Join-Path $repositoryRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExecutable)) {
    throw 'Create the repository .venv and install backend dependencies first. See README.md.'
}
Push-Location (Join-Path $repositoryRoot 'backend')
try {
    & $pythonExecutable -m pytest
    if ($LASTEXITCODE -ne 0) { throw 'Backend tests failed.' }
} finally { Pop-Location }
Push-Location (Join-Path $repositoryRoot 'frontend')
try {
    foreach ($script in @('test', 'typecheck', 'build')) {
        & npm.cmd run $script
        if ($LASTEXITCODE -ne 0) { throw "Frontend $script failed." }
    }
} finally { Pop-Location }
