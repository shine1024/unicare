//go:build !linux && !windows

package probe

import (
	"errors"
	"runtime"
)

func OS() (string, string, error) {
	return "", runtime.GOOS, errors.New("Windows와 Linux만 지원합니다")
}
