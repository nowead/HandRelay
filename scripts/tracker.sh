#!/usr/bin/env bash
# 손 추적기를 Windows 의 Python 으로 실행한다. WSL 에는 웹캠이 없어서 Windows 에서 연다.
# 보통은 up.sh 가 켠다. 웹캠은 콘솔에서 켤 때까지 열지 않는다.
# 처음 실행할 때 Windows 쪽에 전용 가상환경(%LOCALAPPDATA%\HandRelay\venv)을 만든다.
#   ./scripts/tracker.sh              # 0번 웹캠
#   ./scripts/tracker.sh --camera 1   # 다른 웹캠
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
appdata="$(cd /mnt/c && cmd.exe /c 'echo %LOCALAPPDATA%' 2>/dev/null | tr -d '\r')"
python="$(wslpath "$appdata")/HandRelay/venv/Scripts/python.exe"

if [ ! -x "$python" ]; then
  echo "Windows 가상환경을 만드는 중 (처음 한 번, 몇 분 걸린다)"
  py.exe -3 -m venv "$appdata\\HandRelay\\venv"
  "$python" -m pip install --disable-pip-version-check -r "$(wslpath -w "$repo/tracker/requirements.txt")"
fi

# Windows 에서 본 WSL 의 주소. 컨테이너의 UDP 포트가 이 주소에 열려 있다.
host="$(ip -4 -o addr show eth0 | awk '{print $4}' | cut -d/ -f1)"
exec "$python" -X utf8 -u "$(wslpath -w "$repo/tracker/hand_tracker.py")" --host "$host" "$@"
