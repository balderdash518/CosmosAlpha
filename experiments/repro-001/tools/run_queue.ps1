# Run the full CosmosAlpha experiments one after another (mining -> LightGBM per universe).
# Start detached so it survives closing the app:
#   Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','E:\yifei\CosmosAlpha\data\tools\run_queue.ps1'
# Progress: C:\Users\Administrator\cosmosalpha-runs\logs\queue.txt
param(
    [string[]]$Universes = @('csi300', 'csi500', 'csi1000'),
    [string]$Tag = '001',
    [int]$FactorWorkers = 2
)
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $repo
. (Join-Path $repo '.env.ps1') | Out-Null
$logDir = 'C:\Users\Administrator\cosmosalpha-runs\logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$queueLog = Join-Path $logDir 'queue.txt'
$python = Join-Path $repo '.venv\Scripts\python.exe'

function Write-Queue([string]$msg) {
    "$(Get-Date -Format 's') $msg" | Out-File -FilePath $queueLog -Append -Encoding utf8
}

function Invoke-Step([string]$name, [string[]]$arguments) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    Write-Queue "START $name"
    $p = Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $repo `
        -WindowStyle Hidden -PassThru -Wait `
        -RedirectStandardOutput (Join-Path $logDir "$name.summary.json") `
        -RedirectStandardError (Join-Path $logDir "$name.log")
    $minutes = [math]::Round($sw.Elapsed.TotalMinutes, 1)
    Write-Queue "END   $name exit=$($p.ExitCode) minutes=$minutes"
    return $p.ExitCode
}

Write-Queue "QUEUE start universes=$($Universes -join ',') tag=$Tag pid=$PID"
foreach ($u in $Universes) {
    $mineId = "graph-$u-$Tag"
    $modelId = "lgbm-$u-$Tag"
    $code = Invoke-Step $mineId @('-m', 'cosmosalpha', 'run',
        '--config', "configs/graph_$u.local.toml", '--run-id', $mineId)
    if ($code -ne 0) { Write-Queue "SKIP  $modelId (mining failed)"; continue }
    [void](Invoke-Step $modelId @('-m', 'cosmosalpha', 'train-lightgbm',
        '--config', "configs/lightgbm_$u.local.toml",
        '--source-run-id', $mineId, '--run-id', $modelId,
        '--factor-workers', "$FactorWorkers"))
}
Write-Queue "QUEUE done"
