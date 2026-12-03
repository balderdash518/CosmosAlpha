# Launch one CosmosAlpha mining run as a detached background process.
# Usage (from anywhere):
#   powershell -NoProfile -ExecutionPolicy Bypass -File data\tools\launch_mining.ps1 -Config configs\graph_csi300.local.toml -RunId graph-csi300-001
param(
    [Parameter(Mandatory = $true)][string]$Config,
    [Parameter(Mandatory = $true)][string]$RunId
)
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $repo
. (Join-Path $repo '.env.ps1') | Out-Null
$logDir = 'C:\Users\Administrator\cosmosalpha-runs\logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$stdout = Join-Path $logDir "$RunId.summary.json"
$stderr = Join-Path $logDir "$RunId.log"
$python = Join-Path $repo '.venv\Scripts\python.exe'
$p = Start-Process -FilePath $python `
    -ArgumentList @('-m', 'cosmosalpha', 'run', '--config', $Config, '--run-id', $RunId) `
    -WorkingDirectory $repo -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput $stdout -RedirectStandardError $stderr
"$RunId pid=$($p.Id) started=$(Get-Date -Format s) log=$stderr" |
    Tee-Object -FilePath (Join-Path $logDir 'launches.txt') -Append
