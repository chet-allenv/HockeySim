$ErrorActionPreference = 'Stop'
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$receiptPath = Join-Path $repositoryRoot '.runtime\service-processes.json'
if (-not (Test-Path -LiteralPath $receiptPath)) { Write-Host 'No launcher service receipt exists.'; exit 0 }
$receiptJson = Get-Content -LiteralPath $receiptPath -Raw
try {
    # Use InputObject instead of piping a JSON array into ConvertFrom-Json.
    # Windows PowerShell otherwise can wrap the root array as one receipt,
    # making .id an Object[] and breaking the integer PID conversion below.
    $receipts = ConvertFrom-Json -InputObject $receiptJson -ErrorAction Stop
} catch {
    throw 'The saved service receipt is invalid JSON. No processes were stopped.'
}
if ($null -eq $receipts) { throw 'The saved service receipt is empty. No processes were stopped.' }
$activeReceipts = @()
foreach ($receipt in $receipts) {
    $processId = 0L
    if (-not [long]::TryParse([string]$receipt.id, [ref]$processId) -or $processId -le 0 -or
        [string]::IsNullOrWhiteSpace([string]$receipt.name) -or [string]::IsNullOrWhiteSpace([string]$receipt.started)) {
        throw 'A saved service receipt entry is invalid. No process for that entry was stopped.'
    }
    $serviceProcess = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if (-not $serviceProcess) { continue }
    if ($serviceProcess.ProcessName -ne $receipt.name -or $serviceProcess.StartTime.ToUniversalTime().Ticks -ne ([datetime]$receipt.started).ToUniversalTime().Ticks) {
        throw 'The recorded process identity changed. No unrelated process was stopped.'
    }
    $activeReceipts += [pscustomobject]@{ receipt = $receipt; process = $serviceProcess }
}
# Stop the backend tree first. If Windows denies that operation, keep the
# ChatGPT bridge running instead of leaving an otherwise live backend without it.
foreach ($entry in ($activeReceipts | Sort-Object { if ($_.receipt.tree) { 0 } else { 1 } })) {
    if ($entry.receipt.tree) {
        & taskkill.exe /PID $entry.process.Id /T /F
        if ($LASTEXITCODE -ne 0) { throw 'Could not stop the recorded backend process tree.' }
    } else {
        # The bridge may open a sign-in browser; leave that browser alone.
        Stop-Process -Id $entry.process.Id -Force
    }
}
Remove-Item -LiteralPath $receiptPath
Write-Host 'Launcher services stopped.'
