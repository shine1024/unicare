package probe

import "os"

func OS() (string, string, error) {
	release, err := os.ReadFile("/etc/os-release")
	if err != nil {
		return "", "/etc/os-release", missing("/etc/os-release", err)
	}
	kernel, _ := os.ReadFile("/proc/sys/kernel/osrelease")
	name, err := LinuxName(string(release), string(kernel))
	return name, "/etc/os-release", err
}
