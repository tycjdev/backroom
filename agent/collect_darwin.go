//go:build darwin

package main

import (
	"os/exec"
	"strconv"
	"strings"
	"syscall"
	"time"
)

func run(name string, args ...string) string {
	out, err := exec.Command(name, args...).Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(out))
}

func collectPlatform(inv *Inventory) {
	inv.OS = OSInfo{Family: "darwin", Name: run("sw_vers", "-productName"), Version: run("sw_vers", "-productVersion"),
		Build: run("sw_vers", "-buildVersion"), Kernel: run("uname", "-r")}
	if out, err := exec.Command("system_profiler", "-json", "SPHardwareDataType", "SPApplicationsDataType").Output(); err == nil {
		_ = parseMac(out, inv)
	}
	var st syscall.Statfs_t
	if syscall.Statfs("/", &st) == nil {
		size := float64(st.Blocks) * float64(st.Bsize) / 1e9
		free := float64(st.Bavail) * float64(st.Bsize) / 1e9
		inv.Hardware.Disks = append(inv.Hardware.Disks, Disk{Mount: "/", SizeGB: round1(size), FreeGB: round1(free)})
	}
	inv.LastUser = run("stat", "-f", "%Su", "/dev/console")
	if inv.LastUser == "root" {
		inv.LastUser = ""
	}
	// kern.boottime looks like "{ sec = 1766400000, usec = 0 } ..."
	if b := run("sysctl", "-n", "kern.boottime"); b != "" {
		if i := strings.Index(b, "sec = "); i >= 0 {
			rest := b[i+6:]
			if j := strings.Index(rest, ","); j > 0 {
				if sec, err := strconv.ParseInt(rest[:j], 10, 64); err == nil {
					inv.UptimeSeconds = time.Now().Unix() - sec
				}
			}
		}
	}
}
