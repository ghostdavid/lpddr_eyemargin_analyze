param([string]$DistPath = 'dist', [string]$WorkPath = 'build')
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if ($env:OS -ne 'Windows_NT') { throw 'Run this script on Windows.' }
    & py -3.14-64 -m venv .venv-build
    if ($LASTEXITCODE -ne 0) { throw 'Install Windows x64 Python 3.14 with the Python launcher and Tcl/Tk.' }
    $python = '.\.venv-build\Scripts\python.exe'
    & $python -c "import tkinter, sysconfig; assert sysconfig.get_platform() == 'win-amd64'"
    if ($LASTEXITCODE -ne 0) { throw 'Windows x64 Python with Tk is required.' }
    & $python -m pip install 'PyInstaller==6.16.0'
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller installation failed.' }
    & $python -m PyInstaller --distpath $DistPath --workpath $WorkPath lpddr_eyemargin_analyze.spec
    if ($LASTEXITCODE -ne 0) { throw 'Windows build failed.' }
} finally {
    Pop-Location
}
