# Installs the Basalt watchdog as a Windows scheduled task ("Basalt Watchdog", every 5 minutes).
# Run from an elevated PowerShell:
#   powershell -ExecutionPolicy Bypass -File install-watchdog.ps1
# Optional arguments:
#   -BasaltDir  where basalt lives (must contain _script\stop_server.sh / start_server.sh)
#   -LogDir     where the watchdog writes its log and heartbeat
#   -BaseUrl    the server's address
#   -TaskName   the scheduled task's name (default "Basalt Watchdog")
# Remove the watchdog again with:
#   schtasks /delete /tn "Basalt Watchdog" /f
param(
    [string]$BaseUrl = 'http://127.0.0.1:8080',
    [string]$BasaltDir = (Resolve-Path "$PSScriptRoot\..").Path,
    [string]$LogDir = "$PSScriptRoot\logs",
    [string]$TaskName = 'Basalt Watchdog'
)
$watchdog = Join-Path $PSScriptRoot 'watchdog.ps1'
if (-not (Test-Path $watchdog)) { Write-Error "watchdog.ps1 not found next to this script"; exit 1 }
$action = (New-Object -ComObject 'Schedule.Service' -ErrorAction SilentlyContinue) -ne $null
$cmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$watchdog`"" +
       " -BaseUrl `"$BaseUrl`" -BasaltDir `"$BasaltDir`" -LogDir `"$LogDir`""
schtasks /create /tn "$TaskName" /tr $cmd /sc minute /mo 5 /f | Out-Null
if ($LASTEXITCODE -eq 0) {
  Write-Output "scheduled task '$TaskName' created (every 5 minutes):"
  Write-Output "  $cmd"
  Write-Output "first run in a moment; check $LogDir\watchdog.heartbeat afterwards."
} else {
  Write-Error "schtasks failed (exit $LASTEXITCODE) - try running this window as administrator"
  exit 1
}
