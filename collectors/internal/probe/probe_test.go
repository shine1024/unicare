package probe

import (
	"archive/zip"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func archive(t *testing.T, path, name, content string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	file, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	writer := zip.NewWriter(file)
	entry, _ := writer.Create(name)
	_, _ = entry.Write([]byte(content))
	if err := writer.Close(); err != nil {
		t.Fatal(err)
	}
	_ = file.Close()
}

func TestReadsVersionsFromFiles(t *testing.T) {
	dir := t.TempDir()
	cases := []struct{ release, want string }{
		{"IMPLEMENTOR=\"Eclipse Adoptium\"\nJAVA_VERSION=\"21.0.10\"\nJAVA_RUNTIME_VERSION=\"21.0.10+7-LTS\"\n", "Eclipse Temurin 21.0.10+7"},
		{"IMPLEMENTOR=\"Amazon.com Inc.\"\nJAVA_VERSION=\"1.8.0_422\"\n", "Amazon Corretto 1.8.0_422"},
		{"JAVA_VERSION=\"17.0.2\"\n", "17.0.2"},
	}
	for _, item := range cases {
		_ = os.WriteFile(filepath.Join(dir, "release"), []byte(item.release), 0600)
		if got, _, err := JDK(dir); err != nil || got != item.want {
			t.Errorf("JDK %q: %q %v", item.release, got, err)
		}
	}
	_ = os.WriteFile(filepath.Join(dir, "release"), []byte("JAVA_VERSION=\"unknown\"\n"), 0600)
	if _, _, err := JDK(dir); err == nil {
		t.Error("guessed an unreadable JDK version")
	}
	archive(t, filepath.Join(dir, "tomcat", "lib", "catalina.jar"), "org/apache/catalina/util/ServerInfo.properties",
		"server.info=Apache Tomcat/9.0.71\nserver.number=9.0.71.0\n")
	if got, _, err := Tomcat(filepath.Join(dir, "tomcat")); err != nil || got != "9.0.71" {
		t.Errorf("Tomcat: %q %v", got, err)
	}
	archive(t, filepath.Join(dir, "jenkins.war"), "META-INF/MANIFEST.MF", "Manifest-Version: 1.0\nJenkins-Version: 2.504.3\n")
	if got, _, err := Jenkins(filepath.Join(dir, "jenkins.war")); err != nil || got != "2.504.3" {
		t.Errorf("Jenkins: %q %v", got, err)
	}
	if _, _, err := Tomcat(filepath.Join(dir, "missing")); err == nil || !strings.Contains(err.Error(), "경로를 확인") {
		t.Errorf("missing Tomcat: %v", err)
	}
}

func TestOperatingSystemNames(t *testing.T) {
	linux, err := LinuxName("NAME=\"Rocky Linux\"\nVERSION_ID=\"9.4\"\nPRETTY_NAME=\"Rocky Linux 9.4 (Blue Onyx)\"\n", "5.14.0-427.el9.x86_64\n")
	if err != nil || linux != "Rocky Linux 9.4 (kernel 5.14.0-427.el9.x86_64)" {
		t.Errorf("Linux: %q %v", linux, err)
	}
	query := "\r\nHKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\r\n" +
		"    ProductName    REG_SZ    Windows 10 Pro\r\n    DisplayVersion    REG_SZ    23H2\r\n" +
		"    CurrentBuildNumber    REG_SZ    22631\r\n    UBR    REG_DWORD    0x11fa\r\n"
	if windows, err := WindowsName(query); err != nil || windows != "Windows 11 Pro 23H2 (10.0.22631.4602)" {
		t.Errorf("Windows: %q %v", windows, err)
	}
	if _, err := WindowsName("garbage"); err == nil {
		t.Error("accepted unreadable registry output")
	}
}
