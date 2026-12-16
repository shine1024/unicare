package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"unicare/collectors/internal/config"
	"unicare/collectors/internal/observation"
	"unicare/collectors/internal/probe"
)

type entry struct {
	ComponentKey  string `json:"component_key"`
	ComponentName string `json:"component_name"`
	InstanceKey   string `json:"instance_key"`
	VersionType   string `json:"version_type"`
	RawVersion    string `json:"raw_version"`
	Source        string `json:"source"`
}

// collect reads every configured installation. Failures are reported, never replaced by a guess.
func collect(settings *config.Config) ([]entry, []string) {
	entries, problems := []entry{}, []string{} // Empty lists, not null: a failed scan is still a report.
	add := func(component, instance, version, source string, err error) {
		if err != nil {
			problems = append(problems, fmt.Sprintf("%s %s: %v", component, instance, err))
			return
		}
		entries = append(entries, entry{
			ComponentKey: "pkg:generic/" + strings.ToLower(component), ComponentName: component, InstanceKey: instance,
			VersionType: "installed", RawVersion: version, Source: "collector: " + source,
		})
	}
	version, source, err := probe.OS()
	add("OS", "default", version, source, err)
	for _, target := range settings.Targets {
		version, source, err := probe.Read(target.Component, target.Path)
		add(target.Component, target.Instance, version, source, err)
	}
	return entries, problems
}

func scan(args []string) {
	options := flag.NewFlagSet("scan", flag.ExitOnError)
	file := options.String("config", "collector.conf", "settings file")
	dryRun := options.Bool("dry-run", false, "print what would be sent without signing or sending")
	_ = options.Parse(args)
	input, err := os.Open(*file)
	if err != nil {
		log.Fatalf("설정 파일을 열지 못했습니다: %v", err)
	}
	settings, err := config.Parse(input)
	_ = input.Close()
	if err != nil {
		log.Fatalf("설정 파일 오류: %v", err)
	}
	entries, problems := collect(settings)
	for _, item := range entries {
		fmt.Printf("%-8s %-8s %s\n", item.ComponentName, item.InstanceKey, item.RawVersion)
	}
	for _, problem := range problems {
		fmt.Printf("실패     %s\n", problem)
	}
	if *dryRun {
		return
	}
	online := strings.HasPrefix(settings.Output, "https://") || strings.HasPrefix(settings.Output, "http://")
	mode := map[bool]string{true: "agent", false: "collector"}[online]
	payload := map[string]json.RawMessage{}
	payload["observations"], _ = json.Marshal(entries)
	payload["probe_errors"], _ = json.Marshal(append([]string{}, problems...))
	key := settings.Key
	if !filepath.IsAbs(key) {
		key = filepath.Join(filepath.Dir(*file), key)
	}
	signed, err := observation.Sign(payload, key, settings.KeyID, mode)
	if err != nil {
		log.Fatalf("서명하지 못했습니다: %v", err)
	}
	if online {
		err = send(settings.Output, signed, filepath.Join(filepath.Dir(*file), "pending"))
	} else {
		err = save(settings.Output, signed)
	}
	if err != nil {
		log.Fatal(err)
	}
}

func save(folder string, signed []byte) error {
	if err := os.MkdirAll(folder, 0700); err != nil {
		return err
	}
	path := filepath.Join(folder, fmt.Sprintf("unicare-%s.json", time.Now().Format("20060102-150405")))
	if err := observation.WriteNew(path, signed); err != nil {
		return err
	}
	fmt.Printf("저장했습니다: %s (UniCARE 자산·수집 화면에서 올리세요)\n", path)
	return nil
}

// send delivers earlier undelivered files first, and keeps this one for the next run if the server is unreachable.
func send(target string, signed []byte, pending string) error {
	address, err := url.Parse(target)
	loopback := address != nil && (address.Hostname() == "127.0.0.1" || address.Hostname() == "localhost")
	if err != nil || address.User != nil || (address.Scheme != "https" && !loopback) {
		return errors.New("output 주소는 https:// 이어야 합니다")
	}
	if err := os.MkdirAll(pending, 0700); err != nil {
		return err
	}
	path := filepath.Join(pending, fmt.Sprintf("%d.json", time.Now().UnixNano()))
	if err := observation.WriteNew(path, signed); err != nil {
		return err
	}
	client := &http.Client{Timeout: 15 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	files, _ := filepath.Glob(filepath.Join(pending, "*.json"))
	for _, file := range files {
		data, err := os.ReadFile(file)
		if err != nil {
			return err
		}
		response, err := client.Post(target, "application/json", bytes.NewReader(data))
		if err != nil {
			return fmt.Errorf("서버에 연결하지 못했습니다. 다음 실행 때 다시 보냅니다 (%d건 대기)", len(files))
		}
		_ = response.Body.Close()
		switch {
		case response.StatusCode == http.StatusOK || response.StatusCode == http.StatusCreated:
			_ = os.Remove(file)
		case response.StatusCode >= 500:
			return fmt.Errorf("서버 오류 %d. 다음 실행 때 다시 보냅니다", response.StatusCode)
		default:
			_ = os.Rename(file, file+".rejected") // Keep it for review; resending would be refused again.
			return fmt.Errorf("서버가 거절했습니다 (%d). 키 등록과 설정을 확인하세요: %s", response.StatusCode, file+".rejected")
		}
	}
	fmt.Println("보냈습니다.")
	return nil
}
