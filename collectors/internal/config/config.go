// Package config reads the collector settings file that the customer's administrator edits.
//
//	key = /etc/unicare/collector.key
//	key_id = env06-linux
//	output = https://unicare.example/api/v1/inventory/snapshots   (or a folder for offline transfer)
//
//	[JDK]
//	path = /opt/java/jdk-21
//
//	[Tomcat batch]
//	path = /opt/tomcat-batch
package config

import (
	"bufio"
	"fmt"
	"io"
	"strings"
)

// Components that can be read from an installation path. The OS is always detected.
var Components = map[string]bool{"JDK": true, "Tomcat": true, "Jenkins": true}

type Target struct {
	Component string
	Instance  string
	Path      string
}

type Config struct {
	Environment string
	Key         string
	KeyID       string
	Output      string
	Targets     []Target
}

func Parse(input io.Reader) (*Config, error) {
	config := &Config{}
	var target *Target
	seen := map[string]bool{}
	scanner := bufio.NewScanner(input)
	for number := 1; scanner.Scan(); number++ {
		line := strings.TrimSpace(strings.TrimPrefix(scanner.Text(), "\ufeff"))
		if line == "" || strings.HasPrefix(line, "#") || strings.HasPrefix(line, ";") {
			continue
		}
		fail := func(message string) (*Config, error) { return nil, fmt.Errorf("%d번째 줄: %s", number, message) }
		if strings.HasPrefix(line, "[") {
			if !strings.HasSuffix(line, "]") {
				return fail("구역 이름은 [JDK]처럼 대괄호로 닫아야 합니다")
			}
			words := strings.Fields(line[1 : len(line)-1])
			if len(words) == 0 || len(words) > 2 || !Components[words[0]] {
				return fail("구역은 [JDK], [Tomcat], [Jenkins] 중 하나이고 뒤에 구분 이름을 하나 붙일 수 있습니다")
			}
			instance := "default"
			if len(words) == 2 {
				instance = words[1]
			}
			if seen[words[0]+"/"+instance] {
				return fail("같은 구역이 두 번 있습니다. 여러 개면 [Tomcat main], [Tomcat batch]처럼 이름을 붙이세요")
			}
			seen[words[0]+"/"+instance] = true
			config.Targets = append(config.Targets, Target{Component: words[0], Instance: instance})
			target = &config.Targets[len(config.Targets)-1]
			continue
		}
		name, value, found := strings.Cut(line, "=")
		name, value = strings.TrimSpace(name), strings.Trim(strings.TrimSpace(value), `"`)
		if !found || value == "" {
			return fail("'이름 = 값' 형식이어야 합니다")
		}
		switch {
		case target != nil && name == "path":
			target.Path = value
		case target == nil && name == "environment":
			config.Environment = value
		case target == nil && name == "key":
			config.Key = value
		case target == nil && name == "key_id":
			config.KeyID = value
		case target == nil && name == "output":
			config.Output = value
		default:
			return fail(fmt.Sprintf("알 수 없는 항목 %q", name))
		}
	}
	if err := scanner.Err(); err != nil {
		return nil, err
	}
	if config.Key == "" || config.KeyID == "" || config.Output == "" {
		return nil, fmt.Errorf("key, key_id, output은 꼭 적어야 합니다")
	}
	for _, target := range config.Targets {
		if target.Path == "" {
			return nil, fmt.Errorf("[%s %s] 구역에 path가 없습니다", target.Component, target.Instance)
		}
	}
	return config, nil
}
