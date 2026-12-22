//go:build !linux && !windows && !darwin

package main

import "runtime"

func collectPlatform(inv *Inventory) {
	inv.OS = OSInfo{Family: "linux", Name: runtime.GOOS}
}
