"""대화 API 부하 시험(고도화 3단계 PR 5). 동시 사용자 N명이 각자 대화 하나에서 턴을 차례로 보낸다.

    uv run --package watt-be python infra/scripts/load_test.py --base-url http://127.0.0.1:8001 --label 제한후

- api 는 session 모드로 미리 띄워 둔다. 제한 전/후는 api 를 WATT_MAX_CONCURRENT_QUERIES 등을 바꿔 다시 띄워 비교한다
- 사용자는 실행마다 공개 가입(POST /api/auth/register)으로 새로 만든다(아이디 접두어 + 임의 비밀번호, 어디에도 적지 않음)
- 응답시간·실패율(시간 초과·429·409)은 클라이언트에서, 토큰/초는 qa_history.run_log.llm_usage 의 출력 토큰 합 ÷ 걸린 시간
  (DB 는 api 와 같은 WATT_DB_HOST·WATT_DB_PORT·WATT_DB_NAME·WATT_APP_DB_USER·WATT_APP_DB_PASSWORD 로 읽는다)
- 질문 문장은 이 시험용으로 쓴 일반 문장이다(공개 질문 아님). 결과는 커밋하지 않는다(--out 은 저장소 밖에)
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import math
import os
import secrets
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass

TURNS = ("보령 #1 태양광 2025년 3월 발전량 합계는?", "4월은요?", "신보령 #1 태양광은요?")


@dataclass
class Call:
    user: int
    turn: int
    outcome: str  # ok | busy | rate_limited | turn_in_progress | conversation_full | timeout | http_<code> | error
    elapsed_s: float


class Client:
    """사용자 한 명(쿠키 하나)."""

    def __init__(self, base_url: str, timeout: float) -> None:
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def post(self, path: str, body: dict | None = None) -> tuple[int, dict]:
        req = urllib.request.Request(self.base + path, data=json.dumps(body or {}).encode(), method="POST")
        req.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(req, timeout=self.timeout) as res:
                return res.status, json.loads(res.read() or b"{}")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")


def _outcome(status: int, body: dict) -> str:
    if status == 200:
        return "ok"
    code = (body.get("detail") or {}).get("error_code") if isinstance(body.get("detail"), dict) else None
    return code if status in (409, 429) and code else f"http_{status}"


def make_users(base_url: str, count: int, timeout: float) -> list[Client]:
    prefix = f"load{secrets.token_hex(3)}"
    clients = []
    for i in range(count):
        client = Client(base_url, timeout)
        body = {"login_id": f"{prefix}-u{i:02d}", "name": f"부하 {i}", "password": secrets.token_urlsafe(18)}
        status, out = client.post("/api/auth/register", body)
        if status != 201:
            sys.exit(f"가입 실패 {status}: {out}")
        clients.append(client)
    return clients


def run_user(client: Client, user: int, barrier: threading.Barrier, calls: list[Call], lock: threading.Lock) -> None:
    status, out = client.post("/api/conversations")
    if status != 200:
        raise RuntimeError(f"대화 만들기 실패 {status}: {out}")
    url = f"/api/conversations/{out['conversation_id']}/turns"
    barrier.wait()
    for turn, question in enumerate(TURNS, 1):
        started = time.perf_counter()
        try:
            outcome = _outcome(*client.post(url, {"question": question}))
        except TimeoutError:
            outcome = "timeout"
        except (urllib.error.URLError, OSError, ValueError) as exc:
            outcome = "timeout" if "timed out" in str(exc) else "error"
        with lock:
            calls.append(Call(user, turn, outcome, time.perf_counter() - started))


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


class Tokens:
    """qa_history 에서 이 실행의 사용자 행(가입 접두어)만 센다."""

    def __init__(self, prefix: str) -> None:
        import psycopg  # be 의존성. 이 스크립트는 uv run --package watt-be 로 돌린다

        env = os.environ
        self.conn = psycopg.connect(
            host=env.get("WATT_DB_HOST", "localhost"),
            port=int(env.get("WATT_DB_PORT") or 5432),
            dbname=env.get("WATT_DB_NAME", "watt_local"),
            user=env.get("WATT_APP_DB_USER", "watt_app"),
            password=env.get("WATT_APP_DB_PASSWORD", ""),
            autocommit=True,
        )
        self.prefix = prefix

    def since(self, started_at: float) -> tuple[int, int, int, float | None]:
        """(행 수, 입력 토큰 합, 출력 토큰 합, 마지막 행 시각 epoch 초). llm_usage = {쓰임새: {input_tokens, output_tokens}}."""
        sql = (
            "SELECT count(*), coalesce(sum(u.i), 0), coalesce(sum(u.o), 0), extract(epoch FROM max(h.created_at))"
            " FROM app.qa_history h"
            " LEFT JOIN LATERAL (SELECT sum((p.value->>'input_tokens')::int) AS i, sum((p.value->>'output_tokens')::int) AS o"
            "   FROM jsonb_each(coalesce(h.run_log->'llm_usage', '{}'::jsonb)) p) u ON true"
            " WHERE h.user_login LIKE %s AND h.created_at >= to_timestamp(%s)"
        )
        rows, tin, tout, last = self.conn.execute(sql, (self.prefix + "-%", started_at)).fetchone()
        return int(rows), int(tin), int(tout), float(last) if last is not None else None


def scenario(clients: list[Client], users: int, tokens: Tokens | None, drain_s: float) -> dict:
    calls: list[Call] = []
    lock = threading.Lock()
    barrier = threading.Barrier(users + 1)
    threads = [
        threading.Thread(target=run_user, args=(clients[i], i, barrier, calls, lock), daemon=True) for i in range(users)
    ]
    for t in threads:
        t.start()
    barrier.wait()
    started_at, started = time.time(), time.perf_counter()
    for t in threads:
        t.join()
    wall = time.perf_counter() - started
    counts: dict[str, int] = {}
    for c in calls:
        counts[c.outcome] = counts.get(c.outcome, 0) + 1
    ok = [c.elapsed_s for c in calls if c.outcome == "ok"]
    row = {
        "users": users,
        "requests": len(calls),
        "outcomes": counts,
        "ok_mean_s": statistics.fmean(ok) if ok else None,
        "ok_p95_s": _p95(ok),
        "all_mean_s": statistics.fmean([c.elapsed_s for c in calls]),
        "all_p95_s": _p95([c.elapsed_s for c in calls]),
        "fail_rate": 1 - len(ok) / len(calls) if calls else None,
        "wall_s": wall,
        "calls": [asdict(c) for c in calls],
    }
    if tokens is not None:
        row |= _drain(tokens, started_at, counts.get("ok", 0) + counts.get("timeout", 0), drain_s)
    return row


def _drain(tokens: Tokens, started_at: float, expected: int, drain_s: float) -> dict:
    """시간 초과로 끊은 요청도 서버는 끝까지 처리한다. 이력 행이 다 들어올 때까지 기다린 뒤 토큰/초를 잰다."""
    deadline = time.time() + drain_s
    rows, tin, tout, last = tokens.since(started_at)
    while rows < expected and time.time() < deadline:
        time.sleep(3)
        rows, tin, tout, last = tokens.since(started_at)
    busy_s = (last - started_at) if last else None
    return {
        "saved_rows": rows,
        "input_tokens": tin,
        "output_tokens": tout,
        "server_busy_s": busy_s,
        "tokens_per_s": tout / busy_s if busy_s else None,  # 출력 토큰/초
        "all_tokens_per_s": (tin + tout) / busy_s if busy_s else None,  # 입력 포함(대부분 프롬프트 처리)
    }


def _fmt(v: float | None, digits: int = 1) -> str:
    return "-" if v is None else f"{v:.{digits}f}"


def table(label: str, rows: list[dict]) -> str:
    out = [
        f"### {label}",
        "",
        "| 동시 사용자 | 요청 | 성공 | 성공 평균(초) | 성공 p95(초) | 전체 p95(초) | 실패율 | 시간 초과 | 429 busy | 429 rate | 409 | 출력 토큰/초 | 입력 포함 토큰/초 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        o = r["outcomes"]
        out.append(
            f"| {r['users']} | {r['requests']} | {o.get('ok', 0)} | {_fmt(r['ok_mean_s'])} | {_fmt(r['ok_p95_s'])}"
            f" | {_fmt(r['all_p95_s'])} | {_fmt(100 * r['fail_rate'], 0)}% | {o.get('timeout', 0)}"
            f" | {o.get('busy', 0)} | {o.get('rate_limited', 0)}"
            f" | {o.get('turn_in_progress', 0) + o.get('conversation_full', 0)} | {_fmt(r.get('tokens_per_s'))}"
            f" | {_fmt(r.get('all_tokens_per_s'), 0)} |"
        )
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--label", default="부하 시험")
    ap.add_argument("--users", default="1,3,5,10", help="동시 사용자 수 목록")
    ap.add_argument("--timeout", type=float, default=60.0, help="요청 하나의 시간 초과(초)")
    ap.add_argument("--cooldown", type=float, default=61.0, help="시나리오 사이 쉬는 초(사용자 분당 한도 창)")
    ap.add_argument("--drain", type=float, default=600.0, help="이력 행을 기다리는 최대 초")
    ap.add_argument("--no-db", action="store_true", help="토큰/초를 재지 않는다")
    ap.add_argument("--out", help="원자료 JSON 경로(저장소 밖)")
    args = ap.parse_args()
    sizes = [int(n) for n in args.users.split(",")]
    clients = make_users(args.base_url, max(sizes), args.timeout)
    prefix = None if args.no_db else _login_prefix(clients[0])
    tokens = Tokens(prefix) if prefix else None
    rows = []
    for i, n in enumerate(sizes):
        if i:
            time.sleep(args.cooldown)
        rows.append(scenario(clients, n, tokens, args.drain))
        print(f"{args.label} 동시 {n}명: {rows[-1]['outcomes']}", file=sys.stderr, flush=True)
    print(table(args.label, rows))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump({"label": args.label, "turns": list(TURNS), "rows": rows}, fh, ensure_ascii=False, indent=1)


def _login_prefix(client: Client) -> str:
    req = urllib.request.Request(client.base + "/api/me")
    with client.opener.open(req, timeout=client.timeout) as res:
        return json.loads(res.read())["login_id"].rsplit("-", 1)[0]


if __name__ == "__main__":
    main()
