"""제공 데이터가 있어야 도는 테스트만 실행한다 (표준 라이브러리만 사용).

CI에는 제공 데이터가 없어 이 테스트들을 건너뛴다. 나머지 테스트는 CI가 맡으므로 여기서 돌리지 않는다.
대상은 `find_data_dir`을 쓰는 테스트 파일이다. 새 테스트 파일도 이 함수를 쓰면 자동으로 들어간다.

  uv run --all-packages python infra/checks/data_tests.py     # = make test-data

종료 코드: 0 통과 또는 제공 데이터 없음(미실행), 1 실패
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AREAS = ("contracts", "data", "ai", "be")
MARKER = "find_data_dir"
WORKERS = 4
# 공개 20건을 테스트마다 새로 돌려 오래 걸린다. 서로 독립이라 테스트별로 나눠 동시에 돌린다
SPLIT_BY_TEST = ("ai/tests/test_run_public.py", "ai/tests/test_run_public_reproducibility.py")
# PDF 라이브러리(libpango)가 없으면 돌 수 없는 파일
NEEDS_PDF = "be/tests/test_report_export.py"


def test_files(root: Path = ROOT) -> list[str]:
    paths = (path for area in AREAS for path in (root / area / "tests").rglob("test_*.py"))
    return sorted(p.relative_to(root).as_posix() for p in paths if MARKER in p.read_text(encoding="utf-8"))


def jobs(files: list[str], root: Path = ROOT) -> list[list[str]]:
    """동시에 돌릴 묶음. 느린 파일은 테스트별로, 나머지는 영역별로 나눈다. 오래 걸리는 묶음이 앞에 온다."""
    split = [
        [f"{name}::{node.name}"]
        for name in files
        if name in SPLIT_BY_TEST
        for node in ast.parse((root / name).read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    ]
    rest = [name for name in files if name not in SPLIT_BY_TEST]
    by_area = [[name for name in rest if name.startswith(f"{area}/")] for area in AREAS]
    return [*split, *(group for group in by_area if group)]


def child_env() -> dict[str, str]:
    """git hook이 넣는 GIT_*와 LLM 설정을 뺀다. 테스트가 다른 저장소를 보거나 실제 모델을 부르지 않게 한다."""
    return {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "LLM_"))}


def _ok(code: str) -> bool:
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=child_env(), capture_output=True).returncode == 0


def _run(targets: list[str]) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *targets]
    return subprocess.run(command, cwd=ROOT, env=child_env(), capture_output=True, text=True, encoding="utf-8")


def main() -> int:
    if not _ok("import sys; from watt_data.paths import find_data_dir; sys.exit(find_data_dir() is None)"):
        print("DATA_TESTS 미실행: 제공 데이터를 찾지 못했다(make verify-data로 확인). CI도 이 테스트를 건너뛴다")
        return 0
    files = test_files()
    if NEEDS_PDF in files and not _ok("import weasyprint"):
        files.remove(NEEDS_PDF)
        print(f"DATA_TESTS 일부 미실행: {NEEDS_PDF} (libpango 없음)")
    started = time.monotonic()
    groups = jobs(files)
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(_run, groups))
    failed = [result for result in results if result.returncode != 0]
    for result in failed:
        print(result.stdout[-6000:] + result.stderr[-2000:], file=sys.stderr)
    took = f"{len(files)}개 파일, {time.monotonic() - started:.0f}초"
    if failed:
        print(f"DATA_TESTS 실패: 묶음 {len(groups)}개 중 {len(failed)}개 ({took})", file=sys.stderr)
        return 1
    print(f"DATA_TESTS_OK ({took})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
