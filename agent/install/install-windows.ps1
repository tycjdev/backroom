# Installs the Backroom agent on Windows as a scheduled task that runs as SYSTEM.
# Run in an elevated PowerShell:
#   & ([scriptblock]::Create((iwr https://backroom.example.com/api/v1/agent/downloads/install-windows.ps1 -UseBasicParsing))) -Server https://backroom.example.com -Token bke_...
param(
  [Parameter(Mandatory = $true)][string]$Server,
  [Parameter(Mandatory = $true)][string]$Token
)
$ErrorActionPreference = 'Stop'
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run PowerShell as administrator.' }
$dir = Join-Path $env:ProgramFiles 'Backroom'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$exe = Join-Path $dir 'backroom-agent.exe'
Invoke-WebRequest -UseBasicParsing -Uri "$($Server.TrimEnd('/'))/api/v1/agent/downloads/backroom-agent-windows-amd64.exe" -OutFile $exe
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
