// backroom-agent reports a computer's hardware and installed software to Backroom once a day.
// It is read-only: the server can't send it commands, and it never changes the computer.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"math/rand/v2"
	"os"
	"os/signal"
	"syscall"
	"time"
)

var Version = "1.0.0"

const usage = `backroom-agent %s: reports this computer's hardware and software to Backroom.

Usage:
  backroom-agent enrol --server https://backroom.example.com --token bke_...
  backroom-agent run       keep running and report once a day (what the service does)
  backroom-agent once      report now and exit
  backroom-agent show      print what would be sent, without sending it
  backroom-agent version

The agent only reads. Backroom can't send it commands.
Config: %s
`

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintf(os.Stderr, usage, Version, defaultConfigPath())
		os.Exit(2)
	}
	cmd, args := os.Args[1], os.Args[2:]
	var err error
	switch cmd {
	case "enrol", "enroll":
		err = cmdEnrol(args)
	case "run":
		err = cmdRun(args)
	case "once":
		err = cmdOnce(args)
	case "show":
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		err = enc.Encode(Collect())
	case "version", "--version", "-v":
		fmt.Println(Version)
	case "help", "--help", "-h":
		fmt.Printf(usage, Version, defaultConfigPath())
	default:
		fmt.Fprintf(os.Stderr, "unknown command %q\n\n", cmd)
		fmt.Fprintf(os.Stderr, usage, Version, defaultConfigPath())
		os.Exit(2)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "backroom-agent:", err)
		os.Exit(1)
	}
}

func cmdEnrol(args []string) error {
	fs := flag.NewFlagSet("enrol", flag.ExitOnError)
	server := fs.String("server", "", "Backroom's address, e.g. https://backroom.example.com")
	token := fs.String("token", os.Getenv("BACKROOM_ENROL_TOKEN"), "enrolment token from Admin > Agents")
	ca := fs.String("ca", "", "PEM file to trust, for a private certificate authority")
	cfgPath := fs.String("config", defaultConfigPath(), "where to keep the agent's key")
	_ = fs.Parse(args)
	if *server == "" || *token == "" {
		return errors.New("--server and --token are both needed")
	}
	c, err := httpClient(*ca)
	if err != nil {
		return err
	}
	var res struct {
		AgentID     int    `json:"agent_id"`
		AgentKey    string `json:"agent_key"`
		ItemID      int    `json:"item_id"`
		ReportEvery int    `json:"report_every_seconds"`
	}
	body := map[string]any{"token": *token, "inventory": Collect()}
	if err := post(context.Background(), c, endpoint(*server, "/agent/enrol"), "", body, &res); err != nil {
		return err
	}
	cfg := Config{Server: *server, AgentKey: res.AgentKey, AgentID: res.AgentID, ItemID: res.ItemID, CAFile: *ca,
		EveryHours: float64(res.ReportEvery) / 3600, LastReportAt: time.Now()}
	if err := saveConfig(*cfgPath, cfg); err != nil {
		return fmt.Errorf("enrolled, but couldn't save the config: %w", err)
	}
	fmt.Printf("Enrolled. This computer is item %d in Backroom. Config saved to %s\n", res.ItemID, *cfgPath)
	return nil
}

func report(ctx context.Context, cfgPath string) (Config, error) {
	cfg, err := loadConfig(cfgPath)
	if err != nil {
		return cfg, err
	}
	c, err := httpClient(cfg.CAFile)
	if err != nil {
		return cfg, err
	}
	var res struct {
		ReportEvery int `json:"report_every_seconds"`
	}
	if err := post(ctx, c, endpoint(cfg.Server, "/agent/report"), cfg.AgentKey, Collect(), &res); err != nil {
		return cfg, err
	}
	cfg.LastReportAt = time.Now()
	if res.ReportEvery > 0 {
		cfg.EveryHours = float64(res.ReportEvery) / 3600
	}
	return cfg, saveConfig(cfgPath, cfg)
}

func cmdOnce(args []string) error {
	fs := flag.NewFlagSet("once", flag.ExitOnError)
	cfgPath := fs.String("config", defaultConfigPath(), "config file")
	_ = fs.Parse(args)
	if _, err := report(context.Background(), *cfgPath); err != nil {
		return err
	}
	fmt.Println("Reported.")
	return nil
}

func cmdRun(args []string) error {
	fs := flag.NewFlagSet("run", flag.ExitOnError)
	cfgPath := fs.String("config", defaultConfigPath(), "config file")
	_ = fs.Parse(args)
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	for {
		cfg, err := loadConfig(*cfgPath)
		if err != nil {
			return err
		}
		every := time.Duration(cfg.EveryHours * float64(time.Hour))
		// spread reports out so a whole office doesn't report in the same minute
		jitter := time.Duration(rand.Int64N(int64(30 * time.Minute)))
		next := cfg.LastReportAt.Add(every).Add(jitter)
		if wait := time.Until(next); wait > 0 {
			select {
			case <-ctx.Done():
				return nil
			case <-time.After(wait):
			}
		}
		if _, err := report(ctx, *cfgPath); err != nil {
			if errors.Is(err, context.Canceled) {
				return nil
			}
			fmt.Fprintln(os.Stderr, "backroom-agent: report failed:", err)
			if errors.Is(err, errRemoved) {
				// keep the service quiet but alive; try again tomorrow in case it is re-enrolled in place
				cfg.LastReportAt = time.Now()
				_ = saveConfig(*cfgPath, cfg)
				continue
			}
			select {
			case <-ctx.Done():
				return nil
			case <-time.After(time.Hour):
			}
		}
	}
}
