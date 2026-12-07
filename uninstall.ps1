# TG Digest - uninstall (removes the shortcuts and start-up entry and stops the app; keeps your settings and data)
$name = "TG Digest"
Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath("Desktop")) "$name.lnk")
Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath("Startup")) "$name (background).lnk")
$c = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue
if ($c) { Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue }
Write-Host "Removed the shortcuts and start-up entry, and stopped the app." -ForegroundColor Green
Write-Host "To remove everything, delete this folder."
