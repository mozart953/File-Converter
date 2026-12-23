# Builds dist\FileConverter.exe with PyInstaller.
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$python = Join-Path $root 'myenv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw "Virtual environment not found at $python. Create it with 'py -3 -m venv myenv' and install requirements.txt first."
}

& $python -m PyInstaller --noconfirm --clean FileConverter.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed (exit code $LASTEXITCODE)."
}

$exe = Join-Path $root 'dist\FileConverter.exe'
if (-not (Test-Path $exe)) {
    throw "Build finished but $exe was not found."
}

$sizeMb = [math]::Round((Get-Item $exe).Length / 1MB, 1)
Write-Host "Built $exe ($sizeMb MB)"
