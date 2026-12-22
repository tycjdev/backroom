package main

import (
	"net"
	"os"
	"sort"
	"strings"
)

// Inventory is everything the agent sends. It only ever reads; nothing here changes the computer.
type Inventory struct {
	AgentVersion  string     `json:"agent_version"`
	Hostname      string     `json:"hostname"`
	OS            OSInfo     `json:"os"`
	Hardware      Hardware   `json:"hardware"`
	Network       []NIC      `json:"network"`
	LastUser      string     `json:"last_user,omitempty"`
	UptimeSeconds int64      `json:"uptime_seconds,omitempty"`
	Software      []Software `json:"software"`
}

type OSInfo struct {
	Family  string `json:"family"`
	Name    string `json:"name,omitempty"`
	Version string `json:"version,omitempty"`
	Build   string `json:"build,omitempty"`
	Kernel  string `json:"kernel,omitempty"`
}

type Disk struct {
	Mount  string  `json:"mount"`
	SizeGB float64 `json:"size_gb"`
	FreeGB float64 `json:"free_gb"`
}

type Hardware struct {
	Manufacturer string `json:"manufacturer,omitempty"`
	Model        string `json:"model,omitempty"`
	Serial       string `json:"serial,omitempty"`
	Chassis      string `json:"chassis,omitempty"` // laptop, desktop, server, vm
	CPU          string `json:"cpu,omitempty"`
	Cores        int    `json:"cores,omitempty"`
	MemoryMB     int64  `json:"memory_mb,omitempty"`
	Disks        []Disk `json:"disks"`
}

type NIC struct {
	Name string   `json:"name"`
	MAC  string   `json:"mac,omitempty"`
	IPv4 []string `json:"ipv4"`
}

type Software struct {
	Name      string `json:"name"`
	Version   string `json:"version,omitempty"`
	Publisher string `json:"publisher,omitempty"`
}

// Collect gathers the inventory. Collectors that fail leave their part empty rather than stopping the report.
func Collect() Inventory {
	host, _ := os.Hostname()
	inv := Inventory{AgentVersion: Version, Hostname: shortHost(host), Network: networks(), Software: []Software{}}
	inv.Hardware.Disks = []Disk{}
	collectPlatform(&inv)
	inv.Hardware.Chassis = normaliseChassis(inv.Hardware)
	inv.Software = dedupeSoftware(inv.Software)
	return inv
}

func shortHost(h string) string {
	h = strings.TrimSpace(h)
	if h == "" {
		return "unknown"
	}
	return h
}

func networks() []NIC {
	out := []NIC{}
	ifaces, err := net.Interfaces()
	if err != nil {
		return out
	}
	for _, ifc := range ifaces {
		if ifc.Flags&net.FlagLoopback != 0 || ifc.Flags&net.FlagUp == 0 {
			continue
		}
		n := NIC{Name: ifc.Name, MAC: ifc.HardwareAddr.String(), IPv4: []string{}}
		addrs, _ := ifc.Addrs()
		for _, a := range addrs {
			if ipn, ok := a.(*net.IPNet); ok && ipn.IP.To4() != nil {
				n.IPv4 = append(n.IPv4, ipn.IP.String())
			}
		}
		if len(n.IPv4) > 0 || n.MAC != "" {
			out = append(out, n)
		}
	}
	return out
}

var vmHints = []string{"vmware", "virtualbox", "qemu", "kvm", "virtual machine", "xen", "hvm domu", "amazon ec2", "google compute", "parallels", "bochs"}

// normaliseChassis turns firmware chassis codes and model names into laptop, desktop, server or vm.
func normaliseChassis(h Hardware) string {
	low := strings.ToLower(h.Manufacturer + " " + h.Model)
	for _, v := range vmHints {
		if strings.Contains(low, v) {
			return "vm"
		}
	}
	switch h.Chassis {
	case "laptop", "desktop", "server", "vm":
		return h.Chassis
	}
	return chassisFromCode(h.Chassis)
}

// chassisFromCode maps SMBIOS enclosure codes, which Linux and Windows both expose.
func chassisFromCode(code string) string {
	switch strings.TrimSpace(code) {
	case "8", "9", "10", "11", "12", "14", "18", "21", "30", "31", "32":
		return "laptop"
	case "3", "4", "5", "6", "7", "13", "15", "16", "24", "35", "36":
		return "desktop"
	case "17", "23", "25", "28", "29":
		return "server"
	case "1":
		return "vm" // "Other" is what most hypervisors report
	}
	return ""
}

func dedupeSoftware(in []Software) []Software {
	seen := map[string]bool{}
	out := make([]Software, 0, len(in))
	for _, s := range in {
		s.Name = strings.TrimSpace(s.Name)
		s.Version = strings.TrimSpace(s.Version)
		s.Publisher = strings.TrimSpace(s.Publisher)
		if s.Name == "" {
			continue
		}
		k := strings.ToLower(s.Name) + "\x00" + s.Version
		if seen[k] {
			continue
		}
		seen[k] = true
		out = append(out, s)
	}
	sort.Slice(out, func(i, j int) bool { return strings.ToLower(out[i].Name) < strings.ToLower(out[j].Name) })
	return out
}
