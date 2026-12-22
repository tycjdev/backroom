# Installs the Backroom agent on Windows as a scheduled task that runs as SYSTEM.
# Run in an elevated PowerShell:
#   & ([scriptblock]::Create((iwr https://backroom.example.com/api/v1/agent/downloads/install-windows.ps1 -UseBasicParsing))) -Server https://backroom.example.com -Token bke_...
param(
  [Parameter(Mandatory = $true)][string]$Server,
  [Parameter(Mandatory = $true)][string]$Token,
  [switch]$AllowHttp  # only for a trial on a network you trust
)
$ErrorActionPreference = 'Stop'
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run PowerShell as administrator.' }
$Server = $Server.TrimEnd('/')
if ($Server -notmatch '^https://' -and $Server -notmatch '^http://(localhost|127\.0\.0\.1)(:\d+)?$' -and -not $AllowHttp) {
  throw 'Use the https:// address. Over plain http, anyone on the network could swap the download. Add -AllowHttp only for a trial.'
}
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$dir = Join-Path $env:ProgramFiles 'Backroom'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$exe = Join-Path $dir 'backroom-agent.exe'
# Download under another name, check it against the published checksum, and only then put it in place.
$name = 'backroom-agent-windows-amd64.exe'
$new = Join-Path $dir 'backroom-agent.download'
$sums = Join-Path $dir 'SHA256SUMS.download'
try {
  Invoke-WebRequest -UseBasicParsing -Uri "$Server/api/v1/agent/downloads/$name" -OutFile $new
  Invoke-WebRequest -UseBasicParsing -Uri "$Server/api/v1/agent/downloads/backroom-agent-SHA256SUMS" -OutFile $sums
  $line = Get-Content $sums | Where-Object { ($_ -split '\s+\*?', 2)[1] -eq $name } | Select-Object -First 1
  if (-not $line) { throw "The server has no checksum for $name." }
  $want = ($line -split '\s+')[0]
  $got = (Get-FileHash -Algorithm SHA256 -Path $new).Hash
  if ($got -ne $want) { throw "The download is damaged or was changed: its checksum doesn't match. Nothing was installed." }
  # A running agent locks its own file, so stop it before replacing it.
  Stop-ScheduledTask -TaskName 'Backroom agent' -ErrorAction SilentlyContinue
  Get-Process -Name 'backroom-agent' -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe } | Stop-Process -Force
  Move-Item -Force -Path $new -Destination $exe
} finally {
  Remove-Item -Force -ErrorAction SilentlyContinue -Path $new, $sums
}
& $exe enrol --server $Server --token $Token
if ($LASTEXITCODE -ne 0) { throw 'Enrolment failed.' }
# Keep the key readable by SYSTEM and administrators only.
$cfg = Join-Path $env:ProgramData 'Backroom'
icacls $cfg /inheritance:r /grant:r 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' | Out-Null
$action = New-ScheduledTaskAction -Execute $exe -Argument 'run'
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 30) -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName 'Backroom agent' -Action $action -Trigger $trigger -Settings $settings -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
Start-ScheduledTask -TaskName 'Backroom agent'
Write-Host 'Backroom agent installed. It reports once a day.'
