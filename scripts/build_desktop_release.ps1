$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $ProjectRoot

if ($env:OS -ne 'Windows_NT') {
    throw 'A native Windows build is required for MSI/NSIS installers. Run this script in Windows PowerShell.'
}

$RequiredCommands = @('python', 'node', 'npm', 'cargo', 'rustc')
foreach ($Name in $RequiredCommands) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required build tool '$Name' was not found in PATH. Install it, restart the terminal, and retry."
    }
}

$NodeMajor = [int]((& node -p "process.versions.node.split('.')[0]").Trim())
if ($NodeMajor -lt 20) { throw 'Node.js 20 or newer is required by this desktop build.' }

$RustTarget = (& rustc -vV | Select-String '^host:').ToString().Split(':')[1].Trim()
if ($RustTarget -notmatch '^x86_64-pc-windows-msvc$') {
    throw "Expected the native x86_64-pc-windows-msvc Rust target; detected '$RustTarget'."
}
foreach ($Name in @('link.exe', 'rc.exe')) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "MSVC tool '$Name' was not found. Install Visual Studio C++ Build Tools and run this script from Developer PowerShell for VS 2022."
    }
}

Write-Host 'Preflight passed. Building the Windows Python sidecar...' -ForegroundColor Cyan
& (Join-Path $ProjectRoot 'scripts/build_desktop_backend.ps1')
if ($LASTEXITCODE -ne 0) { throw 'Desktop API sidecar build failed.' }

Push-Location (Join-Path $ProjectRoot 'desktop')
try {
    Write-Host 'Installing pinned-range Tauri CLI dependencies...' -ForegroundColor Cyan
    & npm install --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw "npm install failed with exit code $LASTEXITCODE." }

    Write-Host 'Building MSI and NSIS installers...' -ForegroundColor Cyan
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw "Tauri build failed with exit code $LASTEXITCODE." }
}
finally {
    Pop-Location
}

$BundleRoot = Join-Path $ProjectRoot 'desktop/src-tauri/target/release/bundle'
$MsiFiles = @(Get-ChildItem -Path (Join-Path $BundleRoot 'msi') -Filter '*.msi' -File -ErrorAction SilentlyContinue)
$NsisFiles = @(Get-ChildItem -Path (Join-Path $BundleRoot 'nsis') -Filter '*.exe' -File -ErrorAction SilentlyContinue)
if ($MsiFiles.Count -eq 0 -or $NsisFiles.Count -eq 0) {
    throw "Tauri build finished without both MSI and NSIS outputs. Inspect $BundleRoot."
}

$ReleaseDirectory = Join-Path $ProjectRoot 'dist/Desktop-Windows'
if (Test-Path $ReleaseDirectory) { Remove-Item -LiteralPath $ReleaseDirectory -Recurse -Force }
New-Item -ItemType Directory -Force -Path $ReleaseDirectory | Out-Null
$MsiFiles + $NsisFiles | Copy-Item -Destination $ReleaseDirectory -Force

$HashLines = Get-ChildItem -LiteralPath $ReleaseDirectory -File | ForEach-Object {
    $ItemHash = Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256
    "$($ItemHash.Hash)  $($_.Name)"
}
$HashLines | Set-Content -LiteralPath (Join-Path $ReleaseDirectory 'SHA256SUMS.txt') -Encoding UTF8

$Report = @"
# تقرير بناء تطبيق Tawleed لسطح المكتب

- تاريخ البناء UTC: $([DateTime]::UtcNow.ToString('yyyy-MM-dd HH:mm:ss'))
- إصدار التطبيق: 2.0.0
- النظام المستهدف: Windows x64 (MSVC)
- حزم التثبيت: MSI وNSIS
- WebView2: إعداد المثبّت لتنزيل Bootstrapper عند الحاجة؛ يتطلب اتصال إنترنت في تلك الحالة.
- توقيع رقمي: غير مضمّن؛ قد يعرض Windows تحذيراً عند تشغيل الحزمة حتى يتم توقيعها بشهادة موثوقة.

تم نسخ ملفات التثبيت إلى هذا المجلد. راجع SHA256SUMS.txt للتحقق من سلامة الملفات.
"@
$Report | Set-Content -LiteralPath (Join-Path $ReleaseDirectory 'BUILD_REPORT_AR.md') -Encoding UTF8

Write-Host "Windows installers were created successfully: $ReleaseDirectory" -ForegroundColor Green
Get-ChildItem -LiteralPath $ReleaseDirectory -File | Select-Object Name, Length
