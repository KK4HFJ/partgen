# Installs partgen as a Windows service with NSSM (WINDOWS_SETUP.md step 8). Run in an ADMINISTRATOR PowerShell:
#   powershell -ExecutionPolicy Bypass -File C:\partgen\tools\install-service.ps1
# Close the PowerShell window running start.ps1 by hand first: it holds port 8000.
# The service runs as LocalSystem, starts at boot, and NSSM restarts it if it crashes.
$ErrorActionPreference = 'Stop'
$root = 'C:\partgen'
$nssm = "$root\tools\nssm.exe"

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run this from an Administrator PowerShell.'
}
if (-not (Test-Path $nssm)) { throw "nssm.exe not found at $nssm" }
if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Port 8000 is in use. Close the window running start.ps1 (Ctrl+C), then run this again.'
}
if (Get-Service partgen -ErrorAction SilentlyContinue) {
    Write-Host 'partgen service already exists; updating its settings.'
    & $nssm stop partgen | Out-Null
} else {
    & $nssm install partgen powershell.exe "-NoProfile -ExecutionPolicy Bypass -File $root\service\start.ps1"
}
& $nssm set partgen AppDirectory $root
& $nssm set partgen DisplayName 'partgen (part generator API, port 8000)'
& $nssm set partgen Start SERVICE_AUTO_START
& $nssm set partgen AppStdout "$root\service.log"
& $nssm set partgen AppStderr "$root\service.log"
& $nssm set partgen AppRotateFiles 1
& $nssm set partgen AppRotateBytes 5000000
& $nssm set partgen AppStopMethodConsole 3000
& $nssm start partgen

Start-Sleep -Seconds 12
try {
    $h = Invoke-RestMethod http://127.0.0.1:8000/health -TimeoutSec 10
    Write-Host "partgen service is up: slicer found=$($h.prusaslicer_found), OctoPrint configured=$($h.octoprint_configured)"
} catch {
    Write-Host "Service started but /health didn't answer yet. Check $root\service.log"
}
Get-Service partgen | Format-Table Name, Status, StartType
