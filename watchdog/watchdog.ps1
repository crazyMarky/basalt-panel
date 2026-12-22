# Basalt watchdog - keeps the local model server alive (optional companion to the desktop widget).
# Run by Task Scheduler every 5 minutes (install-watchdog.ps1 creates that task for you).
# Healthy = GET <BaseUrl>/health returns "loaded": true. If not, re-probe once after 45 s
# (the server takes ~16-30 s to load), then restart the server the same way you start it by hand:
# <BasaltDir>\_script\stop_server.sh and start_server.sh "0" (Git Bash must be installed).
# Every action is logged to <LogDir>\watchdog.log; every run writes <LogDir>\watchdog.heartbeat
# (the desktop widget reads that heartbeat to tell a watching watchdog from a dead one).
#
# To pause the watchdog on purpose (e.g. you are moving the server elsewhere), create an empty file
# <LogDir>\watchdog.pause - it stands down while that file is younger than 2 h, then resumes watching.
#
# Defaults fit the layout this folder suggests; every path can be overridden on the command line, e.g.
#   powershell -File watchdog.ps1 -BaseUrl http://127.0.0.1:8080 -BasaltDir D:\basalt -LogDir D:\basalt\logs
param(
    [string]$BaseUrl = 'http://127.0.0.1:8080',                # where the basalt server answers
    [string]$BasaltDir = "$PSScriptRoot\..",                   # the deployment: _script\stop_server.sh below it
    [string]$LogDir = "$PSScriptRoot\logs",                    # where the log and the heartbeat go
    [string]$Bash = 'C:\Program Files\Git\bin\bash.exe'        # Git Bash, to run the stop/start scripts
)
$ErrorActionPreference = 'SilentlyContinue'
# Resolve-Path answers with a PathInfo, and on failure the name stands. The ?? operator would be
# shorter but needs PowerShell 7: Task Scheduler runs Windows PowerShell 5.1, which stops the
# whole script at that line.
$resolved = Resolve-Path $BasaltDir -ErrorAction SilentlyContinue
if ($resolved) { $BasaltDir = $resolved.Path }
$LogDir = "$LogDir".TrimEnd('\')
$log = "$LogDir\watchdog.log"

function Log($m) {
  ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) | Add-Content $log
}

# keep the log small
if ((Test-Path $log) -and ((Get-Item $log).Length -gt 1MB)) {
  Get-Content $log -Tail 400 | Set-Content $log -Encoding UTF8
}

function Get-Health {
  $r = curl.exe -s -m 5 --noproxy '*' "$BaseUrl/health" 2>$null
  ($r -match '"loaded":\s*true')
}

# The time of this run, healthy or not: the desktop widget reads it to tell a watching watchdog from a dead one.
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
(Get-Date -Format 'o') | Set-Content "$LogDir\watchdog.heartbeat"

# Stopped on purpose (someone created the pause marker). Leave the server down while the marker is fresh,
# but never for longer than 2 h: a marker left behind by an interrupted job must not switch the
# watchdog off for good.
$pause = "$LogDir\watchdog.pause"
if (Test-Path $pause) {
  if (((Get-Date) - (Get-Item $pause).LastWriteTime).TotalHours -lt 2) { exit 0 }
  Remove-Item $pause
  Log "pause marker was older than 2 h: removed, watching again"
}

if (Get-Health) { exit 0 }

Log "health check failed, re-probing in 45 s (server may still be loading)"
Start-Sleep -Seconds 45
if (Get-Health) { Log "recovered on re-probe (was loading)"; exit 0 }

Log "still unhealthy - restarting basalt (stop_server.sh + start_server.sh)"
& $bash "$BasaltDir\_script\stop_server.sh" 2>&1 | Out-Null
& $bash "$BasaltDir\_script\start_server.sh" '0' 2>&1 | Out-Null

$deadline = (Get-Date).AddMinutes(4)
while ((Get-Date) -lt $deadline) {
  Start-Sleep -Seconds 10
  if (Get-Health) { Log "restart OK: basalt is serving again"; exit 0 }
}
Log "restart FAILED: basalt still not healthy 4 min after restart - check $BasaltDir\server.log and server.err"
exit 1
