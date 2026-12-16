package config

import (
	"strings"
	"testing"
)

func TestParse(t *testing.T) {
	settings, err := Parse(strings.NewReader("\ufeff# 설정\nenvironment = ENV-06\nkey = collector.key\nkey_id = env06\n" +
		"output = C:\\UniCARE\\out\n\n[JDK]\npath = \"C:\\Program Files\\Java\\jdk-21\"\n[Tomcat batch]\npath=/opt/tomcat-batch\n"))
	if err != nil {
		t.Fatal(err)
	}
	if len(settings.Targets) != 2 || settings.Targets[0] != (Target{"JDK", "default", `C:\Program Files\Java\jdk-21`}) ||
		settings.Targets[1] != (Target{"Tomcat", "batch", "/opt/tomcat-batch"}) || settings.Output != `C:\UniCARE\out` {
		t.Fatalf("unexpected %+v", settings)
	}
	base := "key = k\nkey_id = i\noutput = o\n"
	for _, bad := range []string{"", base + "[DB]\npath = x\n", base + "[JDK]\n", base + "[JDK]\npath = a\n[JDK]\npath = b\n",
		base + "unknown = 1\n", base + "[JDK\npath = x\n"} {
		if _, err := Parse(strings.NewReader(bad)); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
}
