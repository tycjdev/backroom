package main

import (
	"bufio"
	"encoding/json"
	"regexp"
	"strconv"
	"strings"
)

// Parsers are kept free of system calls so they can be tested on any machine.

func parseOSRelease(text string) (name, version string) {
	vals := map[string]string{}
	for _, line := range strings.Split(text, "\n") {
		k, v, ok := strings.Cut(strings.TrimSpace(line), "=")
		if !ok {
			continue
		}
		vals[k] = strings.Trim(v, `"'`)
	}
	name = vals["NAME"]
	version = vals["VERSION_ID"]
	if name == "" {
		name = vals["PRETTY_NAME"]
	}
	return
}

// parseDpkgStatus reads /var/lib/dpkg/status and returns installed packages.
func parseDpkgStatus(text string) []Software {
	var out []Software
	var cur Software
	installed := false
	flush := func() {
		if cur.Name != "" && installed {
			out = append(out, cur)
		}
		cur, installed = Software{}, false
	}
	sc := bufio.NewScanner(strings.NewReader(text))
	sc.Buffer(make([]byte, 1024*1024), 1024*1024)
	for sc.Scan() {
		line := sc.Text()
		if line == "" {
			flush()
			continue
		}
		if strings.HasPrefix(line, " ") {
			continue
		}
		k, v, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		v = strings.TrimSpace(v)
		switch k {
		case "Package":
			cur.Name = v
		case "Version":
			cur.Version = v
		case "Maintainer":
			cur.Publisher = strings.TrimSpace(regexp.MustCompile(`<[^>]*>`).ReplaceAllString(v, ""))
		case "Status":
			installed = strings.HasSuffix(v, " installed")
		}
	}
	flush()
	return out
}

// parseRpm reads `rpm -qa --queryformat '%{NAME}\t%{VERSION}-%{RELEASE}\t%{VENDOR}\n'`.
func parseRpm(text string) []Software {
	var out []Software
	for _, line := range strings.Split(text, "\n") {
		parts := strings.Split(line, "\t")
		if len(parts) < 2 || parts[0] == "" || strings.HasPrefix(parts[0], "gpg-pubkey") {
			continue
		}
		s := Software{Name: parts[0], Version: parts[1]}
		if len(parts) > 2 && parts[2] != "(none)" {
			s.Publisher = parts[2]
		}
		out = append(out, s)
	}
	return out
}

func parseMeminfoMB(text string) int64 {
	for _, line := range strings.Split(text, "\n") {
		if strings.HasPrefix(line, "MemTotal:") {
			f := strings.Fields(line)
			if len(f) >= 2 {
				kb, _ := strconv.ParseInt(f[1], 10, 64)
				return kb / 1024
			}
		}
	}
	return 0
}

func parseCPUInfo(text string) (model string, cores int) {
	for _, line := range strings.Split(text, "\n") {
		k, v, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		k = strings.TrimSpace(k)
		if (k == "model name" || k == "Model" || k == "Hardware") && model == "" {
			model = strings.TrimSpace(v)
		}
		if k == "processor" {
			cores++
		}
	}
	return
}

// --- Windows: one PowerShell call returns this JSON ---

type winReport struct {
	Manufacturer string      `json:"manufacturer"`
	Model        string      `json:"model"`
	Serial       string      `json:"serial"`
	Chassis      json.Number `json:"chassis"`
	CPU          string      `json:"cpu"`
	Cores        int         `json:"cores"`
	MemoryBytes  json.Number `json:"memory"`
	OSName       string      `json:"os_name"`
	OSVersion    string      `json:"os_version"`
	OSBuild      string      `json:"os_build"`
	UserName     string      `json:"user"`
	UptimeSec    json.Number `json:"uptime"`
	Disks        []struct {
		Mount string      `json:"mount"`
		Size  json.Number `json:"size"`
		Free  json.Number `json:"free"`
	} `json:"disks"`
	Software []struct {
		Name      string `json:"name"`
		Version   string `json:"version"`
		Publisher string `json:"publisher"`
	} `json:"software"`
}

func parseWindows(raw []byte, inv *Inventory) error {
	var r winReport
	if err := json.Unmarshal(raw, &r); err != nil {
		return err
	}
	inv.OS = OSInfo{Family: "windows", Name: r.OSName, Version: r.OSVersion, Build: r.OSBuild}
	mem, _ := r.MemoryBytes.Int64()
	up, _ := r.UptimeSec.Int64()
	inv.Hardware = Hardware{Manufacturer: r.Manufacturer, Model: r.Model, Serial: r.Serial, Chassis: r.Chassis.String(),
		CPU: strings.TrimSpace(r.CPU), Cores: r.Cores, MemoryMB: mem / (1024 * 1024), Disks: []Disk{}}
	for _, d := range r.Disks {
		size, _ := d.Size.Float64()
		free, _ := d.Free.Float64()
		inv.Hardware.Disks = append(inv.Hardware.Disks, Disk{Mount: d.Mount, SizeGB: round1(size / 1e9), FreeGB: round1(free / 1e9)})
	}
	if u := r.UserName; u != "" {
		if _, after, ok := strings.Cut(u, `\`); ok {
			u = after
		}
		inv.LastUser = u
	}
	inv.UptimeSeconds = up
	for _, s := range r.Software {
		inv.Software = append(inv.Software, Software{Name: s.Name, Version: s.Version, Publisher: s.Publisher})
	}
	return nil
}

// --- macOS: system_profiler -json ---

type macProfile struct {
	Hardware []struct {
		Model  string `json:"machine_model"`
		Name   string `json:"machine_name"`
		Chip   string `json:"chip_type"`
		CPU    string `json:"cpu_type"`
		Cores  string `json:"number_processors"`
		Memory string `json:"physical_memory"`
		Serial string `json:"serial_number"`
	} `json:"SPHardwareDataType"`
	Apps []struct {
		Name    string   `json:"_name"`
		Version string   `json:"version"`
		Path    string   `json:"path"`
		Signed  []string `json:"signed_by"`
	} `json:"SPApplicationsDataType"`
}

var firstInt = regexp.MustCompile(`\d+`)

func parseMac(raw []byte, inv *Inventory) error {
	var p macProfile
	if err := json.Unmarshal(raw, &p); err != nil {
		return err
	}
	if len(p.Hardware) > 0 {
		h := p.Hardware[0]
		inv.Hardware.Manufacturer = "Apple"
		inv.Hardware.Model = h.Name
		if h.Model != "" && h.Name != "" {
			inv.Hardware.Model = h.Name + " (" + h.Model + ")"
		}
		inv.Hardware.Serial = h.Serial
		inv.Hardware.CPU = h.Chip
		if inv.Hardware.CPU == "" {
			inv.Hardware.CPU = h.CPU
		}
		if m := firstInt.FindString(h.Cores); m != "" {
			inv.Hardware.Cores, _ = strconv.Atoi(m)
		}
		if m := firstInt.FindString(h.Memory); m != "" {
			gb, _ := strconv.ParseInt(m, 10, 64)
			if strings.Contains(strings.ToUpper(h.Memory), "TB") {
				gb *= 1024
			}
			inv.Hardware.MemoryMB = gb * 1024
		}
		if strings.Contains(strings.ToLower(h.Name), "macbook") {
			inv.Hardware.Chassis = "laptop"
		} else {
			inv.Hardware.Chassis = "desktop"
		}
	}
	for _, a := range p.Apps {
		if strings.HasPrefix(a.Path, "/System/") || strings.HasPrefix(a.Path, "/Library/Apple/") {
			continue
		}
		s := Software{Name: a.Name, Version: a.Version}
		if len(a.Signed) > 0 {
			s.Publisher = strings.TrimPrefix(a.Signed[0], "Developer ID Application: ")
			if i := strings.LastIndex(s.Publisher, " ("); i > 0 {
				s.Publisher = s.Publisher[:i]
			}
		}
		inv.Software = append(inv.Software, s)
	}
	return nil
}

func round1(f float64) float64 {
	return float64(int64(f*10+0.5)) / 10
}
