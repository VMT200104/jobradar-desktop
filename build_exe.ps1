# Build standalone Windows desktop package dist\JobRadar\JobRadar.exe using .venv
$ErrorActionPreference = "Stop"

Write-Host "=== JobRadar Windows Build ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv\Scripts\pyinstaller.exe")) {
    Write-Host "Installing PyInstaller into .venv..." -ForegroundColor Yellow
    .\.venv\Scripts\python.exe -m pip install pyinstaller
}

.\.venv\Scripts\pyinstaller.exe --noconfirm --clean JobRadar.spec

Copy-Item ".env.example" "dist\JobRadar\.env.example" -Force
if (Test-Path ".env") {
    Copy-Item ".env" "dist\JobRadar\.env" -Force
    Write-Host "Copied local .env into dist\JobRadar\.env" -ForegroundColor Green
}

Write-Host "`nBuild completed: dist\JobRadar\JobRadar.exe" -ForegroundColor Green
