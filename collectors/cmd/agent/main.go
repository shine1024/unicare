package main

import (
	"bytes"
	"context"
	"errors"
	"flag"
	"fmt"
	"log"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"time"

	"unicare/collectors/internal/observation"
)

const maxPending = 64

func endpoint(value string) (*url.URL, error) {
	u, err := url.Parse(value)
	if err != nil || u.User != nil || u.Host == "" || u.RawQuery != "" || u.Fragment != "" {
		return nil, errors.New("invalid endpoint")
	}
	loopback := u.Hostname() == "127.0.0.1" || u.Hostname() == "localhost" || u.Hostname() == "::1"
	if u.Scheme != "https" && !(u.Scheme == "http" && loopback) {
		return nil, errors.New("HTTPS is required for non-loopback endpoints")
	}
	return u, nil
}

func enqueue(dir string, data []byte) error {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return err
	}
	if len(entries) >= maxPending {
		return errors.New("spool limit reached")
	}
	file, err := os.CreateTemp(dir, "*.tmp")
	if err != nil {
		return err
	}
	path := file.Name()
	defer os.Remove(path)
	_, writeErr := file.Write(data)
	syncErr := file.Sync()
	closeErr := file.Close()
	if err := errors.Join(writeErr, syncErr, closeErr); err != nil {
		return err
	}
	return os.Rename(path, filepath.Join(dir, fmt.Sprintf("%020d-%s.json", time.Now().UnixNano(), filepath.Base(path))))
}

func pending(dir string) ([]string, error) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	var files []string
	for _, entry := range entries {
		if entry.Type().IsRegular() && strings.HasSuffix(entry.Name(), ".json") {
			files = append(files, filepath.Join(dir, entry.Name()))
		}
	}
	return files, nil
}

func deliver(ctx context.Context, client *http.Client, target, path string) error {
	data, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, target, bytes.NewReader(data))
	if err != nil {
		return err
	}
	request.Header.Set("Content-Type", "application/json")
	response, err := client.Do(request)
	if err != nil {
		return errors.New("snapshot delivery unavailable")
	}
	_ = response.Body.Close()
	switch response.StatusCode {
	case http.StatusCreated, http.StatusOK:
		return os.Remove(path)
	case http.StatusBadRequest, http.StatusUnauthorized, http.StatusForbidden, http.StatusNotFound,
		http.StatusConflict, http.StatusRequestEntityTooLarge, http.StatusUnprocessableEntity:
		// Keep a rejected file for review. It still counts towards the disk limit.
		log.Printf("snapshot rejected with status %d", response.StatusCode)
		return os.Rename(path, path+".rejected")
	default:
		return fmt.Errorf("snapshot delivery returned %d", response.StatusCode)
	}
}

func main() {
	fixture := flag.String("fixture", "", "local synthetic JSON fixture")
	key := flag.String("key", "", "file containing the private Ed25519 seed")
	keyID := flag.String("key-id", "", "registered agent key ID")
	spool := flag.String("spool", "", "dedicated local spool directory")
	target := flag.String("endpoint", "http://127.0.0.1:8000/api/v1/inventory/snapshots", "snapshot endpoint")
	interval := flag.Duration("interval", time.Minute, "observation interval (at least 5 seconds)")
	flag.Parse()
	address, err := endpoint(*target)
	if err != nil || *interval < 5*time.Second || *spool == "" || *keyID == "" || *fixture == "" || *key == "" {
		log.Fatal("valid endpoint, spool, fixture, key, key ID, and interval are required")
	}
	if err := os.MkdirAll(*spool, 0700); err != nil {
		log.Fatal(err)
	}
	client := &http.Client{
		Timeout:       10 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	delay := *interval
	for ctx.Err() == nil {
		entries, err := pending(*spool)
		if err == nil {
			for _, path := range entries {
				if err = deliver(ctx, client, address.String(), path); err != nil {
					break
				}
			}
		}
		data, collectErr := observation.Synthetic(*fixture, *key, *keyID, "agent")
		if collectErr == nil {
			collectErr = enqueue(*spool, data)
		}
		if collectErr != nil {
			log.Printf("cannot queue snapshot: %v", collectErr)
		}
		if err == nil && collectErr == nil {
			files, readErr := pending(*spool)
			if readErr == nil && len(files) > 0 {
				err = deliver(ctx, client, address.String(), files[0])
			}
		}
		wait := delay
		if err != nil {
			log.Print(err)
			delay = min(max(*interval, 5*time.Minute), 2*delay)
		} else {
			delay = *interval
			wait = delay
		}
		select {
		case <-ctx.Done():
		case <-time.After(wait):
		}
	}
}
