package probe

import (
	"os"
	"os/exec"
	"path/filepath"
)

const versionKey = `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion`

func OS() (string, string, error) {
	// reg.exe ships with every Windows version; it is called by full path so a planted copy is never used.
	root := os.Getenv("SystemRoot")
	if root == "" {
		root = `C:\Windows`
	}
	reg := filepath.Join(root, "System32", "reg.exe")
	output, err := exec.Command(reg, "query", versionKey).Output()
	if err != nil {
		return "", versionKey, err
	}
	name, err := WindowsName(string(output))
	return name, versionKey, err
}
