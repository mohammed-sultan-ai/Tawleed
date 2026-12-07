$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $ProjectRoot

if ($env:OS -ne 'Windows_NT') {
    throw 'The desktop sidecar must be built on Windows to produce tawleed-api.exe.'
}

$PythonCommand = Get-Command python -ErrorAction Stop
$PythonVersion = & $PythonCommand.Source -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
Write-Host "Using Python $PythonVersion at $($PythonCommand.Source)" -ForegroundColor Cyan

& python -c "import fastapi, uvicorn, pydantic, sqlglot, networkx, faker, numpy, pandas, PyInstaller; from presentation.api.main import app" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw 'Build dependencies are missing. Run: python -m pip install -r requirements.txt -r requirements-desktop-build.txt'
}

$BuildRoot = Join-Path $ProjectRoot 'build/desktop'
$WorkPath = Join-Path $BuildRoot 'work'
$DistPath = Join-Path $BuildRoot 'dist'
$SpecPath = Join-Path $BuildRoot 'spec'
$Destination = Join-Path $ProjectRoot 'desktop/binaries/tawleed-api'
$StageDestination = Join-Path $ProjectRoot 'desktop/binaries/tawleed-api.staging'
$BackupDestination = Join-Path $ProjectRoot 'desktop/binaries/tawleed-api.previous'

New-Item -ItemType Directory -Force -Path $BuildRoot, $SpecPath | Out-Null
foreach ($Path in @($StageDestination, $BackupDestination)) {
    if (Test-Path $Path) { Remove-Item -LiteralPath $Path -Recurse -Force }
}

$PyInstallerArgs = @(
    '-m', 'PyInstaller',
    '--noconfirm', '--clean', '--onedir',
    '--name', 'tawleed-api',
    '--distpath', $DistPath,
    '--workpath', $WorkPath,
    '--specpath', $SpecPath,
    '--paths', $ProjectRoot,
    '--collect-all', 'fastapi',
    '--collect-all', 'starlette',
    '--collect-all', 'uvicorn',
    '--collect-all', 'pydantic',
    '--collect-all', 'sqlglot',
    '--collect-all', 'networkx',
    '--collect-all', 'faker',
    '--collect-all', 'numpy',
    '--collect-all', 'pandas',
    '--collect-all', 'anyio',
    '--copy-metadata', 'fastapi',
    '--copy-metadata', 'starlette',
    '--copy-metadata', 'uvicorn',
    '--copy-metadata', 'pydantic',
    '--copy-metadata', 'sqlglot',
    '--copy-metadata', 'networkx',
    '--copy-metadata', 'Faker',
    '--copy-metadata', 'numpy',
    '--copy-metadata', 'pandas',
    '--hidden-import', 'uvicorn.logging',
    '--hidden-import', 'uvicorn.loops.auto',
    '--hidden-import', 'uvicorn.protocols.http.auto',
    '--hidden-import', 'uvicorn.protocols.websockets.auto',
    '--hidden-import', 'uvicorn.lifespan.on',
    '--add-data', 'web;web',
    '--add-data', 'ai;ai',
    '--add-data', 'core;core',
    '--add-data', 'application;application',
    '--add-data', 'domain;domain',
    '--add-data', 'infrastructure;infrastructure',
    '--add-data', 'presentation;presentation',
    '--add-data', 'utils;utils',
    'desktop/backend_entry.py'
)

Write-Host 'Building the local API sidecar with PyInstaller...' -ForegroundColor Cyan
& python @PyInstallerArgs
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE."
}

$BuiltDirectory = Join-Path $DistPath 'tawleed-api'
$BuiltExecutable = Join-Path $BuiltDirectory 'tawleed-api.exe'
if (-not (Test-Path $BuiltExecutable -PathType Leaf)) {
    throw "PyInstaller did not produce the expected executable: $BuiltExecutable"
}

New-Item -ItemType Directory -Force -Path $StageDestination | Out-Null
Copy-Item -Path (Join-Path $BuiltDirectory '*') -Destination $StageDestination -Recurse -Force

$BuildInfo = [ordered]@{
    application = 'Tawleed'
    applicationVersion = '2.0.0'
    component = 'desktop-api-sidecar'
    pythonVersion = $PythonVersion
    architecture = 'windows-x64'
    builtAtUtc = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    entryPoint = 'tawleed-api.exe'
}
$BuildInfo | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $StageDestination 'build-info.json') -Encoding UTF8

# Replace an existing sidecar only after the new build has been generated and verified.
if (Test-Path $Destination) {
    Move-Item -LiteralPath $Destination -Destination $BackupDestination
}
try {
    Move-Item -LiteralPath $StageDestination -Destination $Destination
    if (Test-Path $BackupDestination) {
        Remove-Item -LiteralPath $BackupDestination -Recurse -Force
    }
}
catch {
    if ((Test-Path $BackupDestination) -and -not (Test-Path $Destination)) {
        Move-Item -LiteralPath $BackupDestination -Destination $Destination
    }
    throw
}

$Hash = Get-FileHash -LiteralPath (Join-Path $Destination 'tawleed-api.exe') -Algorithm SHA256
Write-Host "Sidecar ready: $Destination" -ForegroundColor Green
Write-Host "SHA256: $($Hash.Hash)" -ForegroundColor Green
