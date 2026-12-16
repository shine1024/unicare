#!/bin/sh
# Schedule the vulnerability watch on this Mac. Usage: scripts/daily-watch.sh on [hour] | off | status
set -eu
cd "$(dirname "$0")/.."
LABEL=local.unicare.watch
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
TARGET="gui/$(id -u)"
case "${1:-status}" in
on)
    HOUR="${2:-9}"
    case "$HOUR" in [0-9]|1[0-9]|2[0-3]) ;; *) echo "시각은 0~23으로 입력하세요." >&2; exit 2 ;; esac
    mkdir -p .watch
    HOUR="$HOUR" LABEL="$LABEL" PLIST="$PLIST" AGENT_PATH="$(dirname "$(command -v claude)"):/usr/bin:/bin:/usr/sbin:/sbin" \
    .venv/bin/python - <<'PY'
import os, plistlib
root, env = os.getcwd(), {"PATH": os.environ["AGENT_PATH"]}
if "CLAUDE_CONFIG_DIR" in os.environ:
    env["CLAUDE_CONFIG_DIR"] = os.environ["CLAUDE_CONFIG_DIR"]
with open(os.environ["PLIST"], "wb") as file:
    plistlib.dump({
        "Label": os.environ["LABEL"], "WorkingDirectory": root, "EnvironmentVariables": env,
        "ProgramArguments": [f"{root}/.venv/bin/python", "scripts/watch_vulnerabilities.py"],
        "StartCalendarInterval": {"Hour": int(os.environ["HOUR"]), "Minute": 0},
        "StandardOutPath": f"{root}/.watch/watch.log", "StandardErrorPath": f"{root}/.watch/watch.log",
    }, file)
PY
    launchctl bootout "$TARGET/$LABEL" 2>/dev/null || true
    launchctl bootstrap "$TARGET" "$PLIST"
    echo "매일 ${HOUR}시에 점검합니다. 서비스(scripts/run-poc.sh)가 실행 중이어야 합니다." ;;
off)
    launchctl bootout "$TARGET/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    echo "자동 점검을 껐습니다." ;;
status)
    launchctl print "$TARGET/$LABEL" 2>/dev/null | grep -E "state|last exit code|runs =" || echo "자동 점검이 꺼져 있습니다." ;;
*) sed -n 2p "$0"; exit 2 ;;
esac
