# WATT? — 보령·신보령 태양광 근거형 질의응답 Agent

현업 담당자의 자연어 질의에 제공 데이터(발전량·기상·SMP)만 근거로 답하고, 답을 06 스키마 JSON으로 낸다.
이어 묻는 질문(멀티턴)은 코드가 앞 턴 상태(설비·기간·지표)를 합쳐 단일 턴 질문으로 고쳐 쓴 뒤 같은 길로 답한다. LLM에 대화 이력을 넘기지 않는다(`docs/decisions/DEC-20261220-02`).
팀 WATT-TF(에임위드 PoC)에서 시작했다. `poc-final` 태그까지가 PoC이고, 그 뒤로는 채점 경로 없이 시연 경로 하나로 간다(`docs/decisions/DEC-20261218-01`). PoC 때 리뷰 담당은 팀 저장소의 `.github/CODEOWNERS`였다. 영역별 규칙은 각 폴더의 `CLAUDE.md`에 있다 — 그 폴더를 작업할 때 함께 읽는다.

## 불변 규칙

1. **숫자는 코드가 계산한다.** LLM은 도구 계획과 상세 설명(`detail_answer`)만 맡는다. 요약(`answer_summary`)은 코드 템플릿이 쓴다. LLM이 만든 숫자를 `figures`·`answer_summary`·`detail_answer`에 넣지 않는다.
2. **없는 수치는 만들지 않는다.** 데이터가 없으면 `status=partial|refused` + 해당 `data_caveats`.
3. **모든 답은 06 스키마 검증을 통과해야 출력한다** (`contracts/src/watt_contracts/schemas/`).
4. **커널은 프레임워크에 묶지 않는다.** 커널 = `watt_ai.core` → `watt_data.query`·`watt_data.paths` → `watt_contracts`(순수 계산·검증). 여기서 LangChain·LangGraph·벡터DB·DB·웹 서버를 import 하지 않는다. 흐름 제어는 `watt_ai.agent`(LangGraph)에 두고, 부르는 방향은 `agent → core`뿐이다.
5. **질의 문구·query_id로 분기하지 않는다.** 공개 질문 원문·ID·정답값을 코드·프롬프트·예시·테스트에 고정하지 않는다.
6. **LLM 접속정보(주소·모델·키·temperature)는 환경변수로만 읽는다.**
7. **제공 데이터 밖 기능은 만들지 않는다** (외부 예보 수집, 데이터 버전 관리, REC 계산). 문서 RAG도 하지 않는다(검색할 글 문서가 없다).

규칙이나 구조를 바꾸는 결정은 `docs/decisions/`에 기록한다(`/dec`). PoC 때 계획은 [`docs/guides/로드맵.md`](docs/guides/로드맵.md), 멘토 확인사항은 `docs/decisions/DEC-20261027-02`에 있다. 4·5·6번 일부는 `infra/checks/`가 자동으로 막는다.

## 저장소 지도

| 폴더 | 패키지 | 담당 | 내용 |
|---|---|---|---|
| `contracts/` | `watt_contracts` | 전원 | 06 답변 스키마·예시, 공용 코드표(status·caveat), API 스키마 |
| `data/` | `watt_data` | Data | 제공 데이터 경로·해시 확인, 조회·계산 함수, 근거표·알림, ETL·DB 스키마 |
| `ai/` | `watt_ai` | AI | `core` 커널(계산 연결·답 조립·검증·대화 턴 해석), `agent` 흐름 제어(LangGraph 그래프, 바깥 대화 그래프)와 LLM 호출(`ChatOpenAI`)·상세 설명, `ext` 확장·미세조정 데이터, `eval` 평가 도구 |
| `be/` | `watt_be` | BE | FastAPI. `AgentPort`로 ai 호출, DB `app` 스키마 소유, 대화 API·`lg` 체크포인터·`RuntimePolicy`(429·409) |
| `fe/` | (npm) | FE | React + Vite. be의 OpenAPI만 사용 |
| `infra/` | — | Infra | DB 초기화·권한, 점검 스크립트, `checks/`(경계·위생 검사) |
| `docs/` | — | 전원 | `decisions/` 결정로그, `guides/` 안내 |

루트의 `run_batch.py`는 질문 1개를 06 답 1개로 바꾸는 일괄 실행 입구다. 제출 요건은 아니지만 평가 도구(`run_public`·`make score`)가 쓰므로 남긴다.

**의존 방향 (역방향 import 금지, 자동 검사):** `watt_contracts ← watt_data ← watt_ai ← watt_be`, fe → be(HTTP만).
영역끼리는 `watt_contracts`의 타입과 각 패키지의 공개 함수로만 주고받는다. 나중에 폴더째 서비스로 떼어낼 수 있게 하기 위해서다.

## 코드 구조 원칙 (확장성·책임 분리)

- **한 모듈 한 책임.** 입출력·흐름 제어·계산·조립·검증·외부 호출을 한 파일에 섞지 않는다. 모듈 **300줄 상한**(`infra/checks`가 검사, 이전 코드 예외는 분할 task와 함께 관리).
- **확장은 추가로, 수정은 최소로.** 새 도구 = `tools/<도구>.py` 1개 + 레지스트리 등록 1줄, 새 caveat = 규칙 함수 1개 + 규칙표 등록, 새 LLM 공급자 = 클라이언트 어댑터 1개. 분기문(`if metric == …`)을 늘려서 기능을 붙이지 않는다.
- **경계는 타입으로.** 영역·모듈 사이는 `dataclass`·`Protocol`·`watt_contracts` 타입으로 주고받는다(dict 임의 키 전달 금지). 외부 의존(LLM·DB·파일)은 인터페이스 뒤에 두고 주입한다 → 테스트에서 가짜로 교체.
- **설정·코드표는 한 곳.** 환경변수는 `config`, enum·단위·caveat 코드는 `watt_contracts`/도구 스키마에서만 정의한다.
- **순수 함수 우선.** 계산·판정은 입력 → 출력 순수 함수로, 부수효과(파일·로그·네트워크)는 바깥 계층(`cli`·`pipeline`)에서만.
- **테스트는 모듈 단위.** 새 모듈은 같은 이름의 테스트 파일을 둔다(`tools/generation.py` → `tests/test_tool_generation.py`).

## 명령

```bash
uv sync                        # AI 코어와 개발 도구만 (백엔드 제외)
uv sync --all-packages         # 전체 개발
make check                     # 경계·위생 검사 + ruff + pytest (CI가 같은 검사를 돌린다)
make test-data                 # CI가 건너뛰는 제공 데이터 테스트만
uv run python run_batch.py --input q.jsonl --output out/   # 1문항 실행
uv run python -m watt_ai.eval.run_public --report out/public.json   # 공개 20건 일괄 실행
uv run python -m watt_ai.eval.multiturn_accuracy run --data out/multiturn_dev_v2 --agent dialogue --label dev --out out/mt.json   # 멀티턴 개발용 세트
```

## 제공 데이터

저장소에 커밋하지 않는다. `WATT_DATA_DIR`(기본 `data/provided/`)에 00~06 파일을 두고, 바이트 일치는 `data/provided/SHA256SUMS`로 확인한다.
제공 파일은 읽기만 한다(hook이 수정을 막는다).

## 모델 선택 (Opus · Sonnet)

원칙: **결과 품질이 조금이라도 달라지는 일은 Opus, 정해진 절차를 실행·요약하는 일은 Sonnet.** 세션 모델은 `/model`로 바꾼다.

| Opus | Sonnet |
|---|---|
| 커널·흐름 제어 코드(`ai/core`, `ai/agent`, `data/query`, `data/paths`, `contracts`) 설계·구현·디버깅 | 명령 실행과 결과 요약: `/check`, `/run-public`, `/handover`(자동 Sonnet) |
| LLM 도구 정의·프롬프트·질의 해석, 검증기·caveat 규칙 | 기존 패턴을 따르는 be API·fe 화면 구현(UI 키트 사용) |
| 수치 불일치·실패 원인 분석, 판정기준 해석 | compose·Makefile·CI 수정, 의존성 추가, 린트 수정 |
| 영역 경계를 넘는 구조 변경, `contracts` 변경 | 문서 정리·서식, 커밋·PR 본문, 로그·리포트 정리 |
| 결정로그 작성 `/dec`, 서브에이전트 `rule-auditor`·`data-verifier`(자동 Opus) | DB 적재 절차 실행(`make db-*`) |
| 새 화면·새 API의 **설계**(어떤 화면·엔드포인트가 필요한지) | — |

- 지금 세션 모델이 위 표와 다르면 **작업을 시작하기 전에 한 줄로 알린다**(예: "커널 작업이라 Opus 권장"). 사용자가 그대로 하라면 진행한다.
- Opus 세션에서도 테스트·공개 20건 실행처럼 출력이 긴 일은 `/check`·`/run-public`으로 돌린다(Sonnet이 처리해 Opus 토큰을 아낀다).
- 애매하면 Opus. 두 모델이 같은 결과를 낼 것이 분명한 반복 작업만 Sonnet.

## 작업 방식

- **작업 단위는 PR이다.** 무엇을 왜 했는지는 PR 본문과 `docs/decisions/`에 남기고, 큰 흐름은 README의 "고도화에서 한 일"에 정리한다. [`docs/phases/`](docs/phases/README.md)와 `/task`·`/tasks`는 PoC 기록용이라 새 task를 더하지 않는다. 작업 흐름은 [`docs/guides/하네스_사용법.md`](docs/guides/하네스_사용법.md)에 있다.
- 브랜치 `feat|fix|chore|docs/<영역>-<주제>` (예: `feat/ai-multiturn-rewrite`). main 직접 push 금지, PR로만.
- 커밋 `type(영역): 요약` (예: `fix(data): 2025H1 단위 보정 경계일`). 영역 = contracts|data|ai|be|fe|infra|docs.
- 여러 영역의 파일을 함께 고치면 PR 본문에 이유를 적는다. `contracts/` 변경은 쓰는 영역(data·ai·be·fe)의 영향을 함께 적는다.
- **완료 기준:** CI 통과와 제공 데이터 테스트(`make test-data`, `make hooks`를 설치하면 push 때 자동) 통과. 커널이나 흐름 제어를 바꿨으면 공개 20건을 돌려 status 분포 변화를 PR에 적는다.
- 검증 결과는 통과 / 실패 / 미실행으로 나눠 보고한다. 돌리지 않은 검사를 통과로 적지 않는다.
- 실행 결과·로그·리포트는 커밋하지 않는다(`out/`, `reports/`는 gitignore). 필요하면 PR 본문이나 MinIO에 둔다.
- 공용 DB 쓰기, push, PR 병합은 지시받은 범위에서만 한다.
