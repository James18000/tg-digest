# TG Digest - one-click installer
# 1. install dependencies  2. desktop shortcut  3. start in the background at login  4. open the app
$ErrorActionPreference = "Continue"
$dir = $PSScriptRoot
Set-Location $dir
$name = "TG Digest"

Write-Host "== Installing TG Digest ==" -ForegroundColor Cyan

$sysPython = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $sysPython) {
    Write-Host "Python was not found. Install Python 3.10 or newer from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run this again." -ForegroundColor Red
    exit 1
}

# 1. Private environment + dependencies
$venvPy = Join-Path $dir ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "[1/4] Creating a private Python environment..."
    try { & $sysPython -m venv .venv *> $null } catch {}
}
# A venv is sometimes only half created (no pip). If so, remove it and use the fallback.
$venvOk = $false
if (Test-Path $venvPy) {
    try { & $venvPy -m pip --version *> $null; $venvOk = ($LASTEXITCODE -eq 0) } catch {}
    if (-not $venvOk) { Remove-Item -Recurse -Force (Join-Path $dir ".venv") -ErrorAction SilentlyContinue }
}
if ($venvOk) {
    $py = $venvPy
    Write-Host "[1/4] Installing dependencies (about a minute the first time)..."
    & $py -m pip install -q --disable-pip-version-check -r requirements.txt
} else {
    $py = $sysPython
    Write-Host "[1/4] Couldn't create a private environment; installing for the current user instead..."
    & $py -m pip install -q --disable-pip-version-check --user -r requirements.txt
}
if ($LASTEXITCODE -ne 0) { Write-Host "Installing dependencies failed. Check your internet connection and try again." -ForegroundColor Red; exit 1 }

$pyw = Join-Path (Split-Path $py) "pythonw.exe"
if (-not (Test-Path $pyw)) { $pyw = $py }
$appPy = Join-Path $dir "app.py"

# 2/3. Shortcuts
$shell = New-Object -ComObject WScript.Shell
function New-Shortcut($path, $arguments, $desc) {
    $s = $shell.CreateShortcut($path)
    $s.TargetPath = $pyw
    $s.Arguments = $arguments
    $s.WorkingDirectory = $dir
    $s.Description = $desc
    $s.IconLocation = "$env:SystemRoot\System32\shell32.dll,13"
    $s.Save()
}
$desktop = [Environment]::GetFolderPath("Desktop")
$startup = [Environment]::GetFolderPath("Startup")
Write-Host "[2/4] Creating the desktop shortcut..."
New-Shortcut (Join-Path $desktop "$name.lnk") "`"$appPy`"" "Open TG Digest"
Write-Host "[3/4] Starting TG Digest in the background at login (needed for the daily digest)..."
New-Shortcut (Join-Path $startup "$name (background).lnk") "`"$appPy`" --background" "TG Digest background service"

# 4. Launch
Write-Host "[4/4] Starting the app..."
Start-Process -FilePath $pyw -ArgumentList "`"$appPy`"" -WorkingDirectory $dir

Write-Host ""
Write-Host "Done!" -ForegroundColor Green
Write-Host "  - Your browser will open the setup page: http://127.0.0.1:8787"
Write-Host "  - Next time, double-click '$name' on your desktop"
Write-Host "  - It starts in the background when you log in and sends your digest every day"
