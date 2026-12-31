"""Git 인덱스에서 개인 기록, 검토 파일, Unreal의 파일 서버 설정을 점검한다."""
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath


def problems(root):
    # 작업 폴더에서 이미 지웠더라도 다음 커밋에 들어가는 내용은 다를 수 있다.
    entries = subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=root)
    for entry in entries.rstrip(b"\0").split(b"\0"):
        if not entry:
            continue
        metadata, name = entry.split(b"\t", 1)
        path = PurePosixPath(name.decode("utf-8", errors="replace"))
        if set(path.parts) & {".preview", "records", "log"} or path.suffix.lower() == ".mcap":
            yield f"{path} · 개인 검토 자료 또는 실험 기록"
            continue
        if path.suffix.lower() not in {".ini", ".uproject"}:
            continue
        oid = metadata.split()[1].decode("ascii")
        data = subprocess.check_output(["git", "cat-file", "blob", oid], cwd=root).decode("utf-8-sig")
        if path.suffix.lower() == ".ini":
            if re.search(r"(?im)^[ \t]*SecurityToken[ \t]*=[ \t]*\S", data):
                yield f"{path} · 파일 서버 토큰 설정 발견"
        elif path.name == "HandRelayReplay.uproject":
            plugins = {p["Name"]: p.get("Enabled") for p in json.loads(data).get("Plugins", [])}
            if plugins.get("AndroidFileServer") is not False:
                yield f"{path} · AndroidFileServer 비활성 설정 확인 필요"


if __name__ == "__main__":
    issues = list(problems(Path(__file__).resolve().parents[1]))
    for issue in issues:
        print(issue, file=sys.stderr)
    sys.exit(int(bool(issues)))
