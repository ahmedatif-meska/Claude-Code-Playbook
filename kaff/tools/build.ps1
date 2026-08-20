<#
    Full Kaff build chain: icon -> PyInstaller app folder -> KaffSetup.exe.

    Usage:  powershell -ExecutionPolicy Bypass -File tools\build.ps1
#>
[CmdletBinding()]
param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

Write-Host "[1/4] Rendering assets\icon.ico from the logo..." -ForegroundColor Cyan
& $python tools\make_icon.py
if ($LASTEXITCODE -ne 0) { throw "icon generation failed" }

Write-Host "[2/4] Running tests..." -ForegroundColor Cyan
& $python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "tests failed" }

Write-Host "[3/4] Building the app with PyInstaller..." -ForegroundColor Cyan
& $python -m PyInstaller kaff.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$exe = Join-Path $root "dist\Kaff\Kaff.exe"
if (-not (Test-Path $exe)) {
    throw @"
dist\Kaff\Kaff.exe is missing right after a successful build.

Antivirus software often quarantines unsigned PyInstaller executables as a
false positive. Add an exclusion for this folder (or sign the executable), then
build again:
    $root\dist
"@
}

if ($SkipInstaller) {
    Write-Host "Done. App folder: dist\Kaff" -ForegroundColor Green
    exit 0
}

Write-Host "[4/4] Building the installer with Inno Setup..." -ForegroundColor Cyan
$iscc = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $iscc) {
    throw "Inno Setup 6 not found. Install it with: winget install -e --id JRSoftware.InnoSetup"
}

& $iscc installer\kaff_setup.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

Write-Host "Done. Installer: installer\Output\KaffSetup.exe" -ForegroundColor Green
