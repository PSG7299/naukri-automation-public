# Opens the Job Bot menu on Windows. The menu itself is setup/menu.py (the same
# one on Mac); this file only finds Python, so JobBot-Setup.bat and existing
# desktop shortcuts keep working.
param([switch]$FirstRun)
$py = Get-Command python, py -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike "*WindowsApps*" } | Select-Object -First 1
if (-not $py) { throw "Python is needed. Run JobBot-Setup.bat first." }
$menuArgs = @((Join-Path $PSScriptRoot "menu.py"))
if ($FirstRun) { $menuArgs += "--first-run" }
& $py.Source @menuArgs
