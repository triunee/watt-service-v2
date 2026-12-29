"""git pre-push: 답이나 테스트에 영향을 주는 파일이 바뀐 push에서만 data_tests.py를 돌린다.

git이 표준 입력으로 `<로컬 ref> <로컬 sha> <원격 ref> <원격 sha>`를 한 줄씩 준다. 설치: make hooks
종료 코드: 0 push 허용, 1 막음
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE_PREFIXES = ("contracts/", "data/", "ai/", "be/")
CODE_FILES = {"run_batch.py", "pyproject.toml", "uv.lock", "infra/checks/data_tests.py", "infra/checks/pre_push.py"}
DOC_NAMES = {"CLAUDE.md", "README.md"}


def affects_tests(path: str) -> bool:
    if path.rsplit("/", 1)[-1] in DOC_NAMES:
        return False
    return path in CODE_FILES or path.startswith(CODE_PREFIXES)


def pushed_commits(lines: list[str]) -> list[tuple[str, str]]:
    """브랜치 push의 (로컬 sha, 원격 sha). 태그와 브랜치 삭제는 뺀다."""
    rows = [line.split() for line in lines if line.strip()]
    return [
        (local, remote) for _, local, target, remote in rows if target.startswith("refs/heads/") and local.strip("0")
    ]


def _git(*args: str) -> str | None:
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    return result.stdout.strip() if result.returncode == 0 else None


def changed_files(local: str, remote: str) -> list[str] | None:
    """원격에 없던 변경 파일. 기준을 찾지 못하면 None."""
    base = _git("merge-base", local, remote if remote.strip("0") else "origin/main")
    out = _git("diff", "--name-only", "-z", "--no-renames", base, local) if base else None
    return None if out is None else [name for name in out.split("\0") if name]


def main() -> int:
    head = _git("rev-parse", "HEAD")
    needed = False
    for local, remote in pushed_commits(sys.stdin.read().splitlines()):
        files = changed_files(local, remote)
        if files is not None and not any(map(affects_tests, files)):
            continue
        if local != head:
            print(
                "push 막음: 지금 체크아웃한 커밋이 아니라 테스트할 수 없다. 그 브랜치로 옮긴 뒤 push 한다",
                file=sys.stderr,
            )
            return 1
        needed = True
    if not needed:
        print("DATA_TESTS 생략: 코드 변경 없음")
        return 0
    if _git("status", "--porcelain"):
        print("주의: 커밋하지 않은 변경이 있다. 테스트는 push할 커밋이 아니라 작업 폴더 기준으로 돈다", file=sys.stderr)
    print("제공 데이터가 필요한 테스트를 돌린다(CI는 건너뛴다)", flush=True)
    return subprocess.run([sys.executable, str(ROOT / "infra/checks/data_tests.py")], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
