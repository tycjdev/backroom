package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestOSRelease(t *testing.T) {
	n, v := parseOSRelease("NAME=\"Ubuntu\"\nVERSION_ID=\"24.04\"\nPRETTY_NAME=\"Ubuntu 24.04.1 LTS\"\n")
	if n != "Ubuntu" || v != "24.04" {
		t.Fatalf("got %q %q", n, v)
	}
}

func TestDpkgStatus(t *testing.T) {
	text := `Package: curl
Status: install ok installed
Maintainer: Ubuntu Developers <ubuntu-devel@lists.ubuntu.com>
Version: 8.5.0-2ubuntu10
Description: command line tool
 with a continuation line

Package: removed-thing
Status: deinstall ok config-files
Version: 1.0

Package: zlib1g
Status: install ok installed
Version: 1:1.3
`
	got := parseDpkgStatus(text)
	if len(got) != 2 || got[0].Name != "curl" || got[0].Publisher != "Ubuntu Developers" || got[1].Version != "1:1.3" {
		t.Fatalf("got %+v", got)
	}
}

func TestRpm(t *testing.T) {
	got := parseRpm("bash\t5.2.15-3.el9\tRed Hat, Inc.\ngpg-pubkey\tabc\t(none)\nfoo\t1-1\t(none)\n")
	if len(got) != 2 || got[0].Publisher != "Red Hat, Inc." || got[1].Publisher != "" {
		t.Fatalf("got %+v", got)
	}
}

func TestMeminfoAndCPU(t *testing.T) {
	if mb := parseMeminfoMB("MemTotal:       16473464 kB\nMemFree: 1 kB\n"); mb != 16087 {
		t.Fatalf("mem %d", mb)
	}
	m, c := parseCPUInfo("processor\t: 0\nmodel name\t: Intel Xeon\nprocessor\t: 1\nmodel name\t: Intel Xeon\n")
	if m != "Intel Xeon" || c != 2 {
		t.Fatalf("cpu %q %d", m, c)
	}
}

func TestChassis(t *testing.T) {
	cases := map[string]Hardware{
		"laptop":  {Chassis: "10"},
		"desktop": {Chassis: "3"},
		"server":  {Chassis: "23"},
		"vm":      {Manufacturer: "VMware, Inc.", Model: "VMware7,1", Chassis: "1"},
	}
	for want, h := range cases {
		if got := normaliseChassis(h); got != want {
			t.Errorf("%+v: got %q want %q", h, got, want)
		}
	}
}

func TestWindows(t *testing.T) {
	raw := `{"manufacturer":"LENOVO","model":"21HD","serial":"PF3ABCDE","chassis":10,"cpu":"13th Gen Intel(R) Core(TM) i7-1355U ",
	"cores":12,"memory":17179869184,"os_name":"Microsoft Windows 11 Pro","os_version":"10.0.22631","os_build":"22631",
	"user":"TYCJDEV\\bea","uptime":3600,"disks":[{"mount":"C:","size":511000000000,"free":200000000000}],
	"software":[{"name":"Google Chrome","version":"131.0","publisher":"Google LLC"}]}`
	var inv Inventory
	if err := parseWindows([]byte(raw), &inv); err != nil {
		t.Fatal(err)
	}
	if inv.LastUser != "bea" || inv.Hardware.MemoryMB != 16384 || inv.Hardware.Disks[0].SizeGB != 511 || normaliseChassis(inv.Hardware) != "laptop" {
		t.Fatalf("got %+v", inv)
	}
	if inv.Software[0].Publisher != "Google LLC" || inv.OS.Family != "windows" {
		t.Fatalf("software %+v", inv.Software)
	}
}

func TestMac(t *testing.T) {
	raw := `{"SPHardwareDataType":[{"machine_model":"Mac15,12","machine_name":"MacBook Air","chip_type":"Apple M3",
	"number_processors":"proc 8:4:4","physical_memory":"16 GB","serial_number":"C02XYZ"}],
	"SPApplicationsDataType":[{"_name":"Slack","version":"4.41","path":"/Applications/Slack.app","signed_by":["Developer ID Application: Slack Technologies, Inc. (BQR82RBBHL)"]},
	{"_name":"Safari","version":"18","path":"/System/Applications/Safari.app"}]}`
	var inv Inventory
	if err := parseMac([]byte(raw), &inv); err != nil {
		t.Fatal(err)
	}
	if inv.Hardware.Chassis != "laptop" || inv.Hardware.MemoryMB != 16384 || inv.Hardware.Cores != 8 {
		t.Fatalf("hw %+v", inv.Hardware)
	}
	if len(inv.Software) != 1 || inv.Software[0].Publisher != "Slack Technologies, Inc." {
		t.Fatalf("sw %+v", inv.Software)
	}
}

func TestDedupe(t *testing.T) {
	got := dedupeSoftware([]Software{{Name: "b"}, {Name: " A ", Version: "1"}, {Name: "a", Version: "1"}, {Name: ""}})
	if len(got) != 2 || got[0].Name != "A" {
		t.Fatalf("got %+v", got)
	}
}

func TestPostSendsBearerAndStopsOn401(t *testing.T) {
	calls := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		if r.Header.Get("authorization") != "Bearer bka_x" {
			t.Errorf("missing bearer")
		}
		w.WriteHeader(401)
		_ = json.NewEncoder(w).Encode(map[string]any{"status": 401, "title": "Unauthorized"})
	}))
	defer srv.Close()
	err := post(context.Background(), srv.Client(), endpoint(srv.URL, "/agent/report"), "bka_x", map[string]string{}, nil)
	if err != errRemoved || calls != 1 {
		t.Fatalf("err %v calls %d", err, calls)
	}
}
