# be/ — watt_be (담당: Infra/BE)

> 권장 모델: 엔드포인트·이력 저장 **설계**는 Opus, 정해진 설계대로 구현·테스트는 Sonnet.

FastAPI 백엔드. **import 가능: `watt_contracts`, `watt_data`, `watt_ai`.**

- ai는 `watt_be.ports.AgentPort` 인터페이스로만 호출한다. 지금은 같은 프로세스(`InProcessAgent`), 서비스 분리 시 HTTP 어댑터로 교체한다.
- 응답 본문은 `watt_contracts`의 06 스키마를 그대로 쓴다. API 스키마(OpenAPI)는 `uv run python -m watt_be.export_openapi`로 `contracts/api/`에 내보내고 fe가 그것만 본다.
- DB 스키마 소유: `app`(질의 이력·피드백). 데이터 스키마는 읽기 전용 계정으로 조회한다.
- 설정은 `watt_be.settings`(환경변수)에서만 읽는다.

## 대화(멀티턴)와 런타임 정책

결정과 측정은 `docs/decisions/DEC-20261220-02`.

| 위치 | 내용 |
|---|---|
| `routes_conversations.py` | `POST /api/conversations`, `POST /api/conversations/{id}/turns`, `GET /api/conversations/{id}`. 턴은 답·되묻기·실패 모두 `app.qa_history`에 남기고 저장한 행으로 답한다 |
| `conversations.py` | `ConversationStore`: `app.conversations` + `qa_history`의 `conversation_id`·`turn_index`·`kind`·`interpretation`. 만든 사람만 읽는다(남의 대화는 404) |
| `conversation_memory.py` | 대화 상태(`slots`·`pending`·`turns`)를 LangGraph `PostgresSaver`(`lg` 스키마, `thread_id` = 대화 ID)에 저장·복원. 테스트는 `InMemorySaver` |
| `ports.py` | `AgentPort.ask_turn(conversation_id, question, query_id)`: 상태를 읽어 `watt_ai.agent.dialogue.respond`에 넘기고 새 상태를 저장. 단일 턴 `ask`는 그대로 |
| `runtime_policy.py` | `RuntimePolicy`(`check_turns`·`enter`·`leave`), 지금은 메모리 구현(워커 1개). HTTP를 모르고 `PolicyDenied`만 던진다. 서버를 늘리면 Redis 구현으로 `app.state.policy`를 바꾼다 |

- 정책 설정(0 = 끔): `WATT_MAX_CONCURRENT_QUERIES`(2) → 429 `busy`, `WATT_USER_QUERIES_PER_MIN`(10) → 429 `rate_limited` + `Retry-After`, `WATT_MAX_CONVERSATION_TURNS`(20) → 409 `conversation_full`. 같은 대화 동시 턴은 409 `turn_in_progress`.
- LLM을 부르는 새 경로를 만들면 `RuntimePolicy`를 건다. 보고서·대시보드처럼 LLM을 부르지 않는 경로는 걸지 않는다.
- 부하 시험: `uv run --package watt-be python infra/scripts/load_test.py --base-url … --label …`(사용법은 파일 머리말). 결과는 커밋하지 않는다.

## 작업 절차

**API 추가·변경**
1. `app.py`에 라우터를 추가한다. ai 호출은 `AgentPort`로만, 응답 본문은 06 스키마를 그대로 쓴다.
2. `be/tests/`에 `FakeAgent`로 테스트(실제 ai 결과는 원본 있을 때만).
3. push하면 `contracts/api/openapi.json`이 자동 갱신된다(로컬은 `make openapi`). fe 담당에게 바뀐 경로·필드를 알린다.

**추적성(멘토 필수 요구)**: 질의·답·보고서는 DB `app` 스키마에 질문, 06 답 전체, 모델·프롬프트 버전, 도구 호출, 검증 결과, 시각을 함께 저장한다. 저장 없이 답만 돌려주는 API를 만들지 않는다.
