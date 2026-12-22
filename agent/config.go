package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"time"
)

// Config is written once at enrolment and read on every run. It holds the device's own key, so it is
// readable by the service account only.
type Config struct {
	Server       string    `json:"server"`
	AgentKey     string    `json:"agent_key"`
	AgentID      int       `json:"agent_id"`
	ItemID       int       `json:"item_id"`
	CAFile       string    `json:"ca_file,omitempty"`
	EveryHours   float64   `json:"every_hours"`
	LastReportAt time.Time `json:"last_report_at"`
}

func defaultConfigPath() string {
	if p := os.Getenv("BACKROOM_AGENT_CONFIG"); p != "" {
		return p
	}
	switch runtime.GOOS {
	case "windows":
		base := os.Getenv("ProgramData")
		if base == "" {
			base = `C:\ProgramData`
		}
		return filepath.Join(base, "Backroom", "agent.json")
	case "darwin":
		return "/Library/Application Support/Backroom/agent.json"
	default:
		return "/etc/backroom-agent/agent.json"
	}
}

func loadConfig(path string) (Config, error) {
	var c Config
	b, err := os.ReadFile(path)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return c, errors.New("not enrolled yet: run `backroom-agent enrol --server URL --token TOKEN` first")
		}
		return c, err
	}
	if err := json.Unmarshal(b, &c); err != nil {
		return c, err
	}
	if c.EveryHours <= 0 {
		c.EveryHours = 24
	}
	return c, nil
}

func saveConfig(path string, c Config) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	b, _ := json.MarshalIndent(c, "", "  ")
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}
