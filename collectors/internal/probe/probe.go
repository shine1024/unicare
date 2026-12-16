// Package probe reads installed versions from files only. It never runs the programs it inspects,
// and it never guesses: an unreadable installation is reported as an error, not as a version.
package probe

import (
	"archive/zip"
	"bufio"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

type Observation struct {
	Component string
	Instance  string
	Version   string
	Source    string
}

// Vendor labels as the ledger writes them, keyed by the IMPLEMENTOR line of a JDK release file.
var vendors = map[string]string{
	"Eclipse Adoptium": "Eclipse Temurin", "Amazon.com Inc.": "Amazon Corretto", "Red Hat, Inc.": "Red Hat OpenJDK",
	"Oracle Corporation": "Oracle", "Azul Systems, Inc.": "Azul Zulu", "Microsoft": "Microsoft OpenJDK",
	"BellSoft": "BellSoft Liberica", "IBM Corporation": "IBM Semeru",
}

func Read(component, path string) (string, string, error) {
	switch component {
	case "JDK":
		return JDK(path)
	case "Tomcat":
		return Tomcat(path)
	case "Jenkins":
		return Jenkins(path)
	}
	return "", "", fmt.Errorf("지원하지 않는 구성요소 %s", component)
}

// JDK reads the release file every JDK and JRE ships in its home folder.
func JDK(home string) (string, string, error) {
	source := filepath.Join(home, "release")
	values, err := properties(source)
	if err != nil {
		return "", source, missing(source, err)
	}
	version := values["JAVA_RUNTIME_VERSION"]
	if version == "" {
		version = values["JAVA_VERSION"]
	}
	version = strings.TrimSuffix(strings.TrimSuffix(version, "-LTS"), "-lts")
	if !regexp.MustCompile(`^\d+(\.\d+)*(_\d+)?(-b\d+)?(\+\d+)?$`).MatchString(version) {
		return "", source, fmt.Errorf("%s에서 버전을 읽지 못했습니다", source)
	}
	if vendor := vendors[values["IMPLEMENTOR"]]; vendor != "" {
		version = vendor + " " + version
	} else if values["IMPLEMENTOR"] != "" {
		version = values["IMPLEMENTOR"] + " " + version
	}
	return version, source, nil
}

// Tomcat reads the version compiled into catalina.jar, which every Tomcat 7 to 11 installation has.
func Tomcat(home string) (string, string, error) {
	source := filepath.Join(home, "lib", "catalina.jar")
	values, err := fromArchive(source, "org/apache/catalina/util/ServerInfo.properties")
	if err != nil {
		return "", source, missing(source, err)
	}
	match := regexp.MustCompile(`^Apache Tomcat/(\d+\.\d+\.\d+)$`).FindStringSubmatch(values["server.info"])
	if match == nil {
		return "", source, fmt.Errorf("%s에서 버전을 읽지 못했습니다", source)
	}
	return match[1], source, nil
}

// Jenkins reads the version from the manifest of jenkins.war.
func Jenkins(war string) (string, string, error) {
	values, err := fromArchive(war, "META-INF/MANIFEST.MF")
	if err != nil {
		return "", war, missing(war, err)
	}
	version := values["Jenkins-Version"]
	if !regexp.MustCompile(`^\d+(\.\d+)+$`).MatchString(version) {
		return "", war, fmt.Errorf("%s에서 버전을 읽지 못했습니다", war)
	}
	return version, war, nil
}

func missing(path string, err error) error {
	if errors.Is(err, os.ErrNotExist) {
		return fmt.Errorf("%s 파일이 없습니다. 설정의 경로를 확인하세요", path)
	}
	return fmt.Errorf("%s을(를) 읽지 못했습니다: %v", path, err)
}

func fromArchive(path, name string) (map[string]string, error) {
	archive, err := zip.OpenReader(path)
	if err != nil {
		return nil, err
	}
	defer archive.Close()
	for _, file := range archive.File {
		if file.Name == name {
			reader, err := file.Open()
			if err != nil {
				return nil, err
			}
			defer reader.Close()
			return parse(io.LimitReader(reader, 1<<20), ":=")
		}
	}
	return nil, fmt.Errorf("%s 안에 %s가 없습니다", filepath.Base(path), name)
}

func properties(path string) (map[string]string, error) {
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	return parse(io.LimitReader(file, 1<<20), "=")
}

// parse reads KEY=VALUE or Key: Value lines, the form of release files, property files and manifests.
func parse(input io.Reader, separators string) (map[string]string, error) {
	values := map[string]string{}
	scanner := bufio.NewScanner(input)
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		index := strings.IndexAny(line, separators)
		if index <= 0 {
			continue
		}
		values[strings.TrimSpace(line[:index])] = strings.Trim(strings.TrimSpace(line[index+1:]), `"`)
	}
	return values, scanner.Err()
}
