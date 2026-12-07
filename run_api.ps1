$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$Required = @('fastapi', 'uvicorn', 'sqlglot', 'networkx', 'faker', 'numpy', 'pandas', 'pydantic')
$Missing = @()
foreach ($Module in $Required) {
    & python -c "import $Module" 2>$null
    if ($LASTEXITCODE -ne 0) { $Missing += $Module }
}
if ($Missing.Count -gt 0) {
    Write-Host "Missing Python dependencies: $($Missing -join ', ')" -ForegroundColor Red
    Write-Host 'Install the requirements in the active environment, then rerun this script.'
    exit 1
}
$env:TAWLEED_HOST = '127.0.0.1'
$env:TAWLEED_PORT = '8765'
Write-Host 'Starting Tawleed API and Web frontend at http://127.0.0.1:8765' -ForegroundColor Cyan
python run_api.py
