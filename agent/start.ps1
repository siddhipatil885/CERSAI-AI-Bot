# Starts the CERSAI bot agent (keep this window open). Run agent\setup.ps1 once first.
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$envFile = Join-Path $Here "agent.env"
if (-not (Test-Path $envFile)) { throw "agent.env not found: run agent\setup.ps1 first." }
foreach ($line in Get-Content $envFile) {
  if ($line -match '^\s*([A-Z_]+)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], "Process") }
}
Set-Location (Join-Path (Split-Path -Parent $Here) "backend")
& (Join-Path $Here ".venv\Scripts\python.exe") -u -m worker.run
