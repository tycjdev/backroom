//go:build linux

package main

import (
	"os"
	"os/exec"
	"strconv"
	"strings"
	"syscall"
)

func readTrim(path string) string {
	b, err := os.ReadFile(path)
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(b))
}

func collectPlatform(inv *Inventory) {
	name, version := parseOSRelease(readTrim("/etc/os-release"))
	var u syscall.Utsname
	kernel := ""
	if syscall.Uname(&u) == nil {
		kernel = utsString(u.Release[:])
	}
	inv.OS = OSInfo{Family: "linux", Name: name, Version: version, Kernel: kernel}

	dmi := "/sys/class/dmi/id/"
	inv.Hardware.Manufacturer = readTrim(dmi + "sys_vendor")
	inv.Hardware.Model = readTrim(dmi + "product_name")
	inv.Hardware.Serial = readTrim(dmi + "product_serial") // readable by root only, which is how the service runs
	inv.Hardware.Chassis = readTrim(dmi + "chassis_type")
	inv.Hardware.CPU, inv.Hardware.Cores = parseCPUInfo(readTrim("/proc/cpuinfo"))
	inv.Hardware.MemoryMB = parseMeminfoMB(readTrim("/proc/meminfo"))
	var st syscall.Statfs_t
	if syscall.Statfs("/", &st) == nil {
		size := float64(st.Blocks) * float64(st.Bsize) / 1e9
		free := float64(st.Bavail) * float64(st.Bsize) / 1e9
		inv.Hardware.Disks = append(inv.Hardware.Disks, Disk{Mount: "/", SizeGB: round1(size), FreeGB: round1(free)})
	}
	if f := strings.Fields(readTrim("/proc/uptime")); len(f) > 0 {
		secs, _ := strconv.ParseFloat(f[0], 64)
		inv.UptimeSeconds = int64(secs)
	}
	if b, err := os.ReadFile("/var/lib/dpkg/status"); err == nil {
		inv.Software = append(inv.Software, parseDpkgStatus(string(b))...)
	} else if path, err := exec.LookPath("rpm"); err == nil {
		out, err := exec.Command(path, "-qa", "--queryformat", "%{NAME}\t%{VERSION}-%{RELEASE}\t%{VENDOR}\n").Output()
		if err == nil {
			inv.Software = append(inv.Software, parseRpm(string(out))...)
		}
	}
}

func utsString[T int8 | uint8](b []T) string {
	out := make([]byte, 0, len(b))
	for _, c := range b {
		if c == 0 {
			break
		}
		out = append(out, byte(c))
	}
	return string(out)
}
