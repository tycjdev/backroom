//go:build windows

package main

import (
	"os/exec"
)

// One read-only PowerShell call. It queries CIM classes and the Uninstall registry keys; it changes nothing.
const winScript = `
$ErrorActionPreference = 'SilentlyContinue'
$cs = Get-CimInstance Win32_ComputerSystem
$bios = Get-CimInstance Win32_BIOS
$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$enc = Get-CimInstance Win32_SystemEnclosure | Select-Object -First 1
$disks = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object { @{ mount = $_.DeviceID; size = [int64]$_.Size; free = [int64]$_.FreeSpace } })
$keys = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
$sw = @(Get-ItemProperty $keys | Where-Object { $_.DisplayName -and -not $_.SystemComponent -and -not $_.ParentKeyName } | ForEach-Object { @{ name = $_.DisplayName; version = [string]$_.DisplayVersion; publisher = [string]$_.Publisher } })
@{
  manufacturer = $cs.Manufacturer; model = $cs.Model; serial = $bios.SerialNumber
  chassis = [int]($enc.ChassisTypes | Select-Object -First 1)
  cpu = $cpu.Name; cores = [int]$cpu.NumberOfLogicalProcessors; memory = [int64]$cs.TotalPhysicalMemory
  os_name = $os.Caption; os_version = $os.Version; os_build = [string]$os.BuildNumber
  user = $cs.UserName; uptime = [int64]((Get-Date) - $os.LastBootUpTime).TotalSeconds
  disks = $disks; software = $sw
} | ConvertTo-Json -Depth 4 -Compress
`

func collectPlatform(inv *Inventory) {
	inv.OS = OSInfo{Family: "windows"}
	out, err := exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", winScript).Output()
	if err != nil {
		return
	}
	_ = parseWindows(out, inv)
}
