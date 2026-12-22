package main

import (
	"bytes"
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"
)

type apiError struct {
	Status int
	Title  string
	Detail string
	Code   string
}

func (e *apiError) Error() string {
	msg := e.Detail
	if msg == "" {
		msg = e.Title
	}
	return fmt.Sprintf("server said %d: %s", e.Status, msg)
}

// errRemoved means the server no longer knows this agent. Retrying won't help.
var errRemoved = errors.New("this agent was removed in Backroom; enrol it again")

func httpClient(caFile string) (*http.Client, error) {
	tr := http.DefaultTransport.(*http.Transport).Clone()
	tr.TLSClientConfig = &tls.Config{MinVersion: tls.VersionTLS12}
	if caFile != "" {
		pem, err := os.ReadFile(caFile)
		if err != nil {
			return nil, err
		}
		pool, err := x509.SystemCertPool()
		if err != nil || pool == nil {
			pool = x509.NewCertPool()
		}
		if !pool.AppendCertsFromPEM(pem) {
			return nil, errors.New("no certificates found in " + caFile)
		}
		tr.TLSClientConfig.RootCAs = pool
	}
	return &http.Client{Transport: tr, Timeout: 60 * time.Second}, nil
}

func endpoint(server, path string) string {
	return strings.TrimRight(server, "/") + "/api/v1" + path
}

// post sends JSON and decodes the reply. It retries network errors and 5xx replies with backoff.
func post(ctx context.Context, c *http.Client, url, bearer string, body, out any) error {
	payload, err := json.Marshal(body)
	if err != nil {
		return err
	}
	wait := 5 * time.Second
	var last error
	for attempt := 1; attempt <= 4; attempt++ {
		req, _ := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewReader(payload))
		req.Header.Set("content-type", "application/json")
		req.Header.Set("user-agent", "backroom-agent/"+Version)
		if bearer != "" {
			req.Header.Set("authorization", "Bearer "+bearer)
		}
		res, err := c.Do(req)
		if err == nil {
			data, _ := io.ReadAll(io.LimitReader(res.Body, 1<<20))
			res.Body.Close()
			if res.StatusCode < 300 {
				if out != nil {
					return json.Unmarshal(data, out)
				}
				return nil
			}
			ae := &apiError{Status: res.StatusCode}
			_ = json.Unmarshal(data, ae)
			if res.StatusCode == http.StatusUnauthorized && bearer != "" {
				return errRemoved
			}
			if res.StatusCode < 500 {
				return ae
			}
			last = ae
		} else {
			last = err
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(wait):
		}
		wait *= 3
	}
	return last
}
