# Load KEY=VALUE lines from .env into the current PowerShell session.
# Usage (from the repository root):  . .\.env.ps1
$envFile = Join-Path $PSScriptRoot '.env'
if (-not (Test-Path $envFile)) { Write-Error ".env not found: $envFile"; return }
foreach ($line in Get-Content $envFile -Encoding UTF8) {
    if ($line -match '^\s*(#|$)') { continue }
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
        $name = $Matches[1]
        $value = $Matches[2].Trim('"').Trim("'")
        if ($value -eq '') { Write-Warning "$name is empty in .env"; continue }
        Set-Item -Path "env:$name" -Value $value
        Write-Host "loaded $name"
    }
}
