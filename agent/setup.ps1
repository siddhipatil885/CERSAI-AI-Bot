<#
  Sets up the CERSAI bot agent on this Windows PC.
    powershell -ExecutionPolicy Bypass -File agent\setup.ps1 -Server https://<api-host> -Token <agent-token>
  Creates agent\.venv, installs the Python packages, and writes agent\agent.env with the settings the
  hosted API hands out to holders of the agent token (database URL, encryption key).
#>
param(
  [Parameter(Mandatory = $true)][string]$Server,
  [Parameter(Mandatory = $true)][string]$Token,
  [string]$Name = $env:COMPUTERNAME,
  [switch]$InstallChromium
)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Here

function Find-Python {
  foreach ($cmd in @("py -3.13", "py -3.12", "py -3.11", "py -3", "python", "python3")) {
    $exe, $arg = $cmd.Split(" ", 2)
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    $extra = @(); if ($arg) { $extra += $arg }
    $v = $null
    try {
      $ErrorActionPreference = "Continue"
      $v = & $exe @extra -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    } catch { $v = $null } finally { $ErrorActionPreference = "Stop" }
    if ($LASTEXITCODE -eq 0 -and $v -and [version]"$v".Trim() -ge [version]"3.11") { return @{ Exe = $exe; Args = $extra } }
  }
  throw "Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run this again."
}

Write-Host "1/4 Checking Python..."
$py = Find-Python
$pyArgs = $py.Args
$venv = Join-Path $Here ".venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
  & $py.Exe @pyArgs -m venv $venv
}
$vpy = Join-Path $venv "Scripts\python.exe"

Write-Host "2/4 Installing packages (a minute or two)..."
& $vpy -m pip install --quiet --upgrade pip
& $vpy -m pip install --quiet -r (Join-Path $Root "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Write-Host "3/4 Fetching agent settings from $Server ..."
$cfg = Invoke-RestMethod -Uri ($Server.TrimEnd("/") + "/agent/config") -Headers @{ "X-Agent-Token" = $Token }
$storage = Join-Path $Here "storage"
@(
  "DATABASE_URL=$($cfg.DATABASE_URL)",
  "ENCRYPTION_KEY=$($cfg.ENCRYPTION_KEY)",
  "STORAGE_BACKEND=db",
  "STORAGE_DIR=$storage",
  "PORTAL_BASE_URL=$($cfg.PORTAL_BASE_URL)",
  "HEADLESS=false",
  "AGENT_NAME=$Name"
) | Set-Content -Encoding ascii (Join-Path $Here "agent.env")

Write-Host "4/4 Checking for a browser..."
$edge = Test-Path "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
$chrome = (Test-Path "$env:ProgramFiles\Google\Chrome\Application\chrome.exe") -or (Test-Path "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe")
if ($InstallChromium -or (-not $edge -and -not $chrome)) {
  & $vpy -m playwright install chromium
}
Write-Host ""
Write-Host "Done. Start the agent with:  powershell -ExecutionPolicy Bypass -File agent\start.ps1" -ForegroundColor Green
