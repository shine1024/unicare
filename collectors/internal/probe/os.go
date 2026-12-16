package probe

import (
	"fmt"
	"regexp"
	"strconv"
	"strings"
)

// LinuxName formats /etc/os-release and the kernel release, for example "Rocky Linux 9.4 (kernel 5.14.0-427)".
func LinuxName(osRelease, kernel string) (string, error) {
	values, err := parse(strings.NewReader(osRelease), "=")
	if err != nil {
		return "", err
	}
	name := strings.TrimSpace(values["NAME"] + " " + values["VERSION_ID"])
	if values["NAME"] == "" || values["VERSION_ID"] == "" {
		name = values["PRETTY_NAME"]
	}
	if name == "" {
		return "", fmt.Errorf("/etc/os-release에서 배포판을 읽지 못했습니다")
	}
	if kernel = strings.TrimSpace(kernel); kernel != "" {
		name += " (kernel " + kernel + ")"
	}
	return name, nil
}

// WindowsName formats the CurrentVersion registry key as `reg query` prints it,
// for example "Windows Server 2022 Standard 21H2 (10.0.20348.2340)".
func WindowsName(query string) (string, error) {
	values := map[string]string{}
	for _, line := range strings.Split(query, "\n") {
		fields := strings.Fields(line)
		if len(fields) >= 3 && strings.HasPrefix(fields[1], "REG_") {
			values[fields[0]] = strings.Join(fields[2:], " ")
		}
	}
	product, build := values["ProductName"], values["CurrentBuildNumber"]
	if product == "" || !regexp.MustCompile(`^\d+$`).MatchString(build) {
		return "", fmt.Errorf("Windows 버전 정보를 읽지 못했습니다")
	}
	number, _ := strconv.Atoi(build)
	if number >= 22000 && strings.HasPrefix(product, "Windows 10") {
		product = "Windows 11" + strings.TrimPrefix(product, "Windows 10") // Windows 11 still reports "Windows 10".
	}
	if display := values["DisplayVersion"]; display != "" {
		product += " " + display
	}
	version := "10.0." + build
	if ubr, err := strconv.ParseInt(strings.TrimPrefix(values["UBR"], "0x"), 16, 64); err == nil && values["UBR"] != "" {
		version += fmt.Sprintf(".%d", ubr)
	}
	return product + " (" + version + ")", nil
}
