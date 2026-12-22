# WATT? — 보령·신보령 태양광 근거형 질의응답 Agent

태양광 설비의 과거 일별 발전량·기상·SMP 데이터만 근거로, 현업 담당자의 자연어 질문에 **수치·근거·데이터 한계**를 밝혀 답하는 Agent입니다.
"거기 발전량은요?", "전달이랑 비교하면?"처럼 앞 질문을 잇는 대화도 받습니다.

경기AI멤버십 채용연계교육에서 5인 팀으로 수행한 PoC를, PoC가 끝난 뒤 혼자 고도화한 개인 저장소입니다.
팀 저장소의 커밋 이력을 그대로 이어받았습니다.

| 구간 | 기간 | 범위 |
|---|---|---|
| 팀 PoC | ~ 2026-11-04, [`poc-final`](https://github.com/triunee/watt-service-v2/tree/poc-final) 태그 | 단일 턴 질의응답, 채점용 실행 경로, 시연 앱. PR·리뷰 기록은 팀 저장소 [WATT-TF/watt-service](https://github.com/WATT-TF/watt-service) |
| 개인 고도화 | 2026-12-17 ~ 12-22 | 채점 경로를 없애고 시연 경로 하나로 정리, LangGraph 에이전트, 멀티턴 대화, Qwen3.5 9B LoRA 직접 학습, 봉인 세트 평가 |

<!-- 화면 캡처: 이어서 질문하기 → 해석 표시 → 상세 답변 -->

## 한눈에

같은 채점기로 잰 결과입니다. 따로 적지 않으면 맥 M3 16GB · Ollama · Q4_K_M · temperature 0, 각 1회 측정입니다. 정확도는 도구와 인자가 모두 맞아야 정답으로 셉니다(strict).

| | 결과 |
|---|---|
| 처음 보는 문장 틀 240건 (봉인) | **97.1%** (233/240) |
| 단일 턴 평가셋 evalC 800건 (봉인) | **99.0%** (792/800) |
| 개수 표현 180건 (봉인) | **100%** |
| 멀티턴 300대화, 두 번째 턴 이후 (봉인) | **98.5%** (318/323), 조용한 추측 0/30 |
| 학습 전 → 후 (evalB 800, RunPod에서 같은 변환·같은 장비) | 원본 Qwen3.5 9B 69.8% → **LoRA 98.1%** |
| 상용 API 기준선 (같은 봉인 세트·프롬프트·채점기) | gpt-4.1-mini: 새 문장 틀 77.9%, evalC 63.3% |
| 응답 시간 (evalC 평균 / p95) | 6.0 / 10.0초, 모델 메모리 4.5GB |

- 서빙 모델은 직접 LoRA 학습한 **Qwen3.5 9B 1차 LoRA, Q4_K_M**입니다([DEC-20261222-01](docs/decisions/DEC-20261222-01-시연-서빙-모델-Qwen-1차-LoRA-Q4.md)).
- 평가셋은 모두 합성 데이터입니다. 실제 현업 질문에서의 정확도가 아닙니다(아래 [한계](#한계)).

## 핵심 설계

- **숫자는 코드가 계산합니다.** LLM은 어떤 조회 도구를 어떤 인자로 부를지만 정하고, 합계·평균·순위·이용률 같은 수치는 계산 함수가 냅니다. 요약 3문장도 코드 템플릿이 씁니다.
- **LLM이 쓰는 문장에도 숫자를 맡기지 않습니다.** 상세 설명(`detail_answer`)은 LLM이 숫자 대신 자리표시자로 쓰고, 코드가 값·항목 이름의 짝과 증감·대소 표현을 검사한 뒤 숫자를 채웁니다. 검사에 걸리면 설명만 비우고 답은 그대로 냅니다.
- **없는 수치는 만들지 않습니다.** 데이터가 없거나 범위를 벗어나면 `partial`·`refused`와 함께 데이터 한계 코드(caveat)를 붙입니다. 모든 답은 JSON 스키마 검증을 통과해야 나갑니다.
- **모델 실수는 코드가 한 번 더 막습니다.** 질문 속 설비·기간과 어긋난 인자, 질문에 없는 조건("일사량 < 0"), 빠진 설비를 찾아 재계획시키고, LLM이 계획을 못 내면 규칙 기반 해석기가 대신합니다.
- **멀티턴은 대화 이력을 LLM에 넘기지 않습니다.** 코드가 앞 턴의 설비·기간·지표를 합쳐 혼자 뜻이 통하는 질문으로 고쳐 쓰고, 단일 턴과 같은 길로 답합니다. 무엇을 물려받았는지 화면에 해석 줄로 보여 주고, 가리키는 설비가 없으면 대화의 첫 질문이라도 추측하지 않고 되묻습니다.
- **커널은 프레임워크에 묶지 않습니다.** 계산·검증 코드(`watt_ai.core`)는 LangChain·LangGraph·DB를 import 하지 않고, 흐름 제어(`watt_ai.agent`)만 LangGraph를 씁니다. 역방향 import·모듈 크기·접속정보 하드코딩은 CI의 자체 검사(`infra/checks/`)가 막습니다.
- **데이터를 밖으로 보내지 않습니다.** 발전사 내부망을 전제로 모델을 로컬(Ollama)에서 돌리고, LangSmith 추적도 끕니다.

## 구조

```mermaid
flowchart LR
    U[사용자] --> FE[fe<br/>React + Vite]
    FE -->|HTTP / OpenAPI| BE[be<br/>FastAPI · RuntimePolicy]
    BE --> DLG[ai.agent.dialogue<br/>멀티턴 바깥 그래프]
    DLG --> AG[ai.agent<br/>LangGraph 질의 그래프]
    AG -->|ChatOpenAI| LLM[(Ollama<br/>Qwen3.5 9B LoRA)]
    AG --> CORE[ai.core 커널<br/>인자 검사 · 답 조립 · 검증 · 턴 해석]
    CORE --> DQ[data.query<br/>조회 · 계산 함수]
    DQ --> CSV[(제공 데이터<br/>CSV)]
    CORE --> C[contracts<br/>답변 스키마 · 코드표]
    BE --> PG[(PostgreSQL<br/>app 이력·문서 · lg 대화 상태)]
```

의존 방향은 `contracts ← data ← ai ← be` 한 방향이고, fe는 be의 OpenAPI로만 통신합니다.

### 질문 하나에 답하는 그래프 (`watt_ai.agent`)

```mermaid
flowchart LR
    S([시작]) --> plan
    plan -->|도구 계획| execute
    plan -->|계획 못 냄| rules["rules<br/>예비 경로"]
    execute -->|검사에서 지적, 재계획| plan
    execute -->|예비 경로로| rules
    execute --> follow_up
    rules --> compose
    follow_up --> compose
    compose --> validate
    validate --> detail["detail<br/>상세 설명"]
    detail --> E([끝])
```

`execute`·`rules`·`compose`·`validate`는 실패하면 바로 끝납니다.

- 노드 하나가 파일 하나입니다. 실패는 예외로 던지지 않고 상태에 적어, 어떤 시도가 왜 실패했는지 기록이 남습니다.
- LLM 호출은 `ChatOpenAI`(OpenAI 호환 서버면 무엇이든)로 하고, 자동 재전송·`OPENAI_*` 환경변수 읽기는 막았습니다. 접속정보는 `LLM_*` 환경변수로만 받습니다.

### 대화 그래프 (`watt_ai.agent.dialogue`)

```mermaid
flowchart LR
    S([시작]) --> understand["understand<br/>턴 해석"]
    understand -->|설비를 못 정함| clarify["clarify<br/>되묻기"]
    understand -->|그 밖| answer_turn["answer_turn<br/>위 그래프로 답"]
    answer_turn --> remember["remember<br/>상태 갱신"]
    clarify --> E([끝])
    remember --> E
```

- `understand`가 이번 문장을 원문 그대로 / 주제 전환 / 물려받기 / 되묻기로 읽고(순수 함수 `core.dialogue`), `answer_turn`이 고쳐 쓴 질문을 위 그래프로 답합니다.
- 다음 턴 상태는 고쳐 쓴 문장이 아니라 **실제로 답을 만든 도구 호출**에서 다시 뽑습니다. 재계획으로 바뀐 경우에도 상태가 어긋나지 않습니다.
- 대화 상태는 LangGraph `PostgresSaver`(스키마 `lg`)에 저장합니다. 동시 질문 수·사용자별 분당 요청·대화당 턴 수는 `RuntimePolicy`가 429·409로 막습니다.

## 기능

| 화면 | 내용 |
|---|---|
| 질문하기 · 이어서 질문하기 | 자연어 질문 → 수치표, 근거(파일·조건·행 수), 데이터 한계, 3문장 요약, 상세 설명. 이어지는 질문은 앞 턴에서 물려받은 설비·기간·지표를 해석 줄로 보여 주며 답하고, 모호하면 선택지 버튼으로 되묻기 |
| 이력 · 검증 로그 | 질문별 답 상태, 도구 호출과 재계획 기록, 단계별 소요 시간, LLM 토큰 수 |
| 알림 | 발전량 행 누락, 단위 보정 구간, 효율 저하일(원인 미확인) 목록·상세, 전후 기간·같은 날 다른 설비 비교 |
| 운영보고서 | 주간·월간 보고서(주간은 자동 생성), HTML·PDF·HWPX 출력, 추정 정산액(주간 SMP 기준 근사) |
| 보관함 | 답변·알림 스크랩과 보고서 관리 |
| 계정 | 회원가입·로그인(세션), 로그인 시도 제한 |

## 결과

### 평가 방법

| 세트 | 건수 | 무엇을 보나 | 비고 |
|---|---|---|---|
| evalB | 800 | 도구·인자 선택(계획 단계) | 개발용. 2차 학습 데이터 보강에 참고했다 |
| evalC | 800 + 개수 표현 180 | 도구·인자 선택 | **봉인.** 개발 중 열지 않고 최종에 한 번만 측정 |
| 새 문장 틀 | 240 | 학습·evalB·evalC에 없는 문장 틀 | **봉인.** 문장 틀에 맞춰진 것인지 일반화인지 가린다 |
| `multiturn_final_v2` | 300대화 | 두 번째 턴 이후 도구·인자 | **봉인.** 정답 이력(gold)·처음부터 끝까지(rollout) 두 방식 |
| 필수 13건 · 변형 240건 | 13 / 240 | 질문부터 답까지(수치·한계·거부·스키마) | PoC 때 팀 기대값. 회귀 확인용 |

- 평가 문장은 설비마스터·기간·도구 선언으로 만든 합성 질문입니다. 공개 질문 원문과 정답은 코드·프롬프트·학습 데이터에 넣지 않고 `eval/leakage.py`가 검사합니다.
- 봉인 세트에서 틀린 문항의 원문은 보지 않았고, 그 결과로 코드나 데이터를 고치지 않았습니다.

### 파인튜닝: 학습 전후

Qwen3.5 9B에 bf16 LoRA(r 16, alpha 32, lr 1e-4, 1 epoch)를 RunPod의 48GB GPU에서 학습했습니다. 맥 Ollama가 실제로 만드는 프롬프트 형식으로 학습 데이터를 렌더링하고, 병합 → GGUF Q4_K_M 변환은 llama.cpp를 Ollama와 같은 빌드(b11845)로 고정했습니다. 원본도 같은 경로로 변환해 비교했습니다.

| 세트 | 원본 Qwen3.5 9B | **LoRA 1차** | 팀 Mistral-Nemo 12B LoRA(기준선) |
|---|---|---|---|
| evalB 인자 일치 | 69.8% | **98.1%** (Pod) / 99.1% (맥) | 96.1% (맥) |
| evalB 도구 호출 없음 | 48건 | **0건** | 0건 |
| 개수 표현 180 | 58.3% | **99.4%** (Pod) / 100% (맥) | 96.7% (맥) |
| 변형 240 (질문부터 답까지) | 77.5% | **99.2%** (Pod) / 100% (맥) | 100% (맥) |

- 원본 모델이 틀린 것은 대부분 이 과제의 규약이었습니다. 데이터 밖 질문을 `refuse` 도구 대신 글로 거절하고, 설비 별칭("신보령태양광", "지상형")을 모르고, SMP 최고·최저를 두 번 나눠 불렀습니다. LoRA가 바로 이 부분을 학습했습니다.
- 처음엔 맥에서 Mistral보다 1.78배 느렸습니다. Qwen3.5의 순환형 상태 때문에 매 요청마다 프롬프트 500~700토큰을 다시 읽는 것이 원인이었고, Ollama `num_batch 128`로 1.15배까지 줄였습니다.

### 2차 학습과 양자화

1차 약점(두 기간 비교, "예상 수익", SMP 최고·최저 등)을 보강한 560건을 더한 데이터(e5)로 2차를 학습하고, 봉인 세트에서 1차와 비교했습니다.

| 세트 | 1차 Q4 | 2차 Q4 |
|---|---|---|
| evalB 800 (개발용) | 99.1% | 99.8% |
| evalC 800 (봉인) | 99.0% | 98.9% |
| 새 문장 틀 240 (봉인) | 97.1% | 97.9% |
| 기간 밖 질문 거부 재현율 (evalC / 새 틀) | 99.2% / 100% | 96.8% / 90% |
| 호출 형식이 깨져 Ollama 500 | 0건 | 4건 |

- 2차의 개발 세트 상승은 보강한 유형에 몰려 있었고, 봉인 세트에서는 1차와 같은 수준이었습니다. 일반화 근거가 아니라고 보고 **1차를 서빙 모델로 정했습니다.**
- Q8_0은 evalB에서 2건 더 맞혔지만 응답이 1.5배 느리고 메모리가 8.7GB라 16GB 맥에서 스왑이 생겨 Q4_K_M으로 정했습니다.

### 상용 API와 비교

같은 시스템 프롬프트·도구 선언·채점기로 gpt-4.1-mini(`2025-04-14` 스냅샷)를 쟀습니다. API용 프롬프트 조정이나 few-shot은 하지 않은 "같은 프롬프트" 기준선입니다.

| 세트 | 자체 LoRA 1차 (맥 M3) | gpt-4.1-mini |
|---|---|---|
| 새 문장 틀 240 | **97.1%** | 77.9% |
| evalC 800 | **99.0%** | 63.3% |
| evalC 개수 180 | **100%** | 40.6% |
| 멀티턴 rollout, 두 번째 턴 이후 | **98.5%** | 77.1% |
| 평균 응답 (evalC) | 6.0초 | **2.0초** |
| 비용 | 로컬 | 단일 턴 1,000건당 약 $0.78 |

- API는 약 3배 빠르지만, 설비 지정(`facility_ids`·본부·"N기")과 도구 선택 규약을 프롬프트만으로 맞추지 못했습니다. API로는 설비 마스터·기간 메타·질문 문구만 보냈고 원천 시계열은 보내지 않았습니다.

### 멀티턴

| 방식 | 개발 세트 rollout | 봉인 세트 rollout |
|---|---|---|
| 대화 이력을 LLM에 그대로 넘김 | 70.3% | — |
| **코드가 상태를 합쳐 고쳐 씀** | 99.1% | **98.5%** (318/323) |

- 이력을 넘기는 방식은 설비를 놓쳐 전체 합계가 조용히 나가는 실패가 컸습니다. 지금 방식은 지나친 되묻기 0/203, 조용한 추측 0/30입니다.
- 이 세트는 설비·기간·지표 세 칸을 틀로 바꿔 만든 합성 대화이고, 해석 코드도 같은 세 칸 모델이라 점수가 높게 나옵니다.

### PoC 결과 (참고)

[`poc-final`](https://github.com/triunee/watt-service-v2/tree/poc-final) 기준, 팀 자체 채점기(`make score`)로 필수 시나리오 13건을 잰 값입니다(2026-11-04, RTX 4060 Laptop 8GB, Ollama, Mistral-Nemo 12B LoRA).
수치 11/11, 데이터 한계 10/10, 거부 2/2, 스키마 1차 통과 13/13, 평균 응답 9.38초. 고도화 뒤에도 같은 13건에서 같은 결과를 유지합니다.

## 고도화에서 한 일

| 단계 | 내용 | 기록 |
|---|---|---|
| 1. 기준선 | 맥에서 팀 Mistral LoRA와 원본 Qwen을 같은 세트로 측정 | — |
| 2. 코어 재구성 | 채점 경로 폐기, 흐름 제어를 `core`에서 `agent`로 분리, LangGraph 그래프·`ChatOpenAI` 전환, 지어낸 조건 검사, 상세 설명 노드, 계획 재생 비교 도구(`eval.replay`, 모델 없이 4,488건 1분) | [DEC-20261218-01](docs/decisions/DEC-20261218-01-채점-경로-폐기-시연-경로-단일화.md), [DEC-20261220-01](docs/decisions/DEC-20261220-01-코어-재구성-마무리.md) |
| 3. 멀티턴 | 대화 커널(턴 해석·고쳐 쓰기), 바깥 그래프, 대화 API와 Postgres 체크포인터, `RuntimePolicy`와 부하 시험, 이어서 질문하기 화면 | [DEC-20261220-02](docs/decisions/DEC-20261220-02-멀티턴-코드-고쳐쓰기-체크포인터-런타임정책.md) |
| 4. 파인튜닝 | Qwen3.5 9B LoRA 1·2차 학습, GGUF 변환 고정, Q4·Q8 비교, 봉인 세트 측정, 상용 API 기준선 | [DEC-20261222-01](docs/decisions/DEC-20261222-01-시연-서빙-모델-Qwen-1차-LoRA-Q4.md), [`ai/finetune/RUNBOOK.md`](ai/finetune/RUNBOOK.md) Q35 |

모든 변경은 PR로 병합했습니다([PR 목록](https://github.com/triunee/watt-service-v2/pulls?q=is%3Apr)). 구조나 규칙을 바꾼 결정은 [docs/decisions/](docs/decisions/)에 남깁니다.

## 내 역할

- **팀 PoC — 백엔드·인프라:** FastAPI 백엔드(질문하기·이력·보관함·검증 로그·알림·운영보고서 API, 세션 로그인과 시도 제한, Agent 연결과 실행 기록), 주간 보고서 생성·자동 생성·HTML·PDF 출력, PostgreSQL 역할·스키마와 최소 권한 설계, Docker Compose 시연 앱, 팀 공용 개발 서버(SSH 터널), PR·병합 Discord 알림
- **개인 고도화 — 전 영역 단독:** 위 표의 AI 코어 재구성, 멀티턴, 파인튜닝과 평가, 그에 맞춘 백엔드·화면 변경

팀 구성은 데이터 1 · AI 2 · 백엔드·인프라 1 · 프런트엔드 1이었습니다. PoC 때 협업 방식은 [`poc-final`의 CLAUDE.md](https://github.com/triunee/watt-service-v2/blob/poc-final/CLAUDE.md)에, 실제 PR과 리뷰 기록은 [팀 저장소](https://github.com/WATT-TF/watt-service/pulls?q=is%3Apr)에 있습니다.

## 한계

- **평가는 합성 데이터입니다.** 사람이 쓴 구어체 질문, 특히 앞 답의 결과값을 가리키는 멀티턴("그날 일사량은?")은 따로 재지 않았습니다.
- **모든 측정은 1회입니다.** 응답 시간 차이는 오차 안일 수 있어 정확도 판단에만 썼습니다.
- **비교 기간을 못 읽으면 바로 앞 같은 길이 기간으로 채웁니다.** 해석 줄에는 보이지만 되묻지 않습니다. 되묻기는 지금 설비에만 있습니다.
- **학습한 GGUF는 저장소에 없습니다.** 파일 sha256과 변환 절차만 기록했습니다.
- 상용 API 비교는 API 쪽 프롬프트 조정 없이 한 번 잰 값입니다.

## 기술 스택

Python 3.12 · uv workspace · LangGraph · LangChain(`ChatOpenAI`) · FastAPI · PostgreSQL · React · Vite · Ollama · llama.cpp(GGUF) · LoRA(PEFT) · RunPod · Docker Compose · GitHub Actions

## 저장소 구조

| 폴더 | 내용 |
|---|---|
| `contracts/` | 영역 간 계약: 답변 스키마, 공용 코드표, 운영보고서 본문 스키마, OpenAPI |
| `data/` | 제공 데이터 로더, 조회·계산 함수, 근거표·알림 생성, ETL·DB 스키마 |
| `ai/` | `core` 커널(인자 검사·답 조립·검증·턴 해석), `agent` 흐름 제어(LangGraph)·LLM 호출, `eval` 평가 도구, `ext` 학습 데이터 생성, `finetune` 학습·변환 스크립트 |
| `be/` | FastAPI 백엔드, 대화 API, 체크포인터, 런타임 정책 |
| `fe/` | React 프런트엔드 |
| `infra/` | DB 초기화·권한, 점검·부하 시험 스크립트, 영역 경계·위생 검사 |
| `docs/` | 결정 기록(`decisions/`), 안내(`guides/`) |

## 실행

```bash
uv sync --all-packages     # 전체 개발 환경
make check                 # 경계·위생 검사 + ruff + pytest
make api                   # 백엔드 개발 서버 (FastAPI, :8000)
make web                   # 화면 개발 서버 (Vite, :5173) — 먼저 npm --prefix fe install
make up                    # 시연 앱 전체(docker): api·web·postgres·minio
```

평가 도구:

```bash
uv run python -m watt_ai.eval.run_public --report out/public.json      # 공개 20건
uv run python -m watt_ai.eval.multiturn_accuracy run --data out/multiturn_dev_v2 --agent dialogue --label dev --out out/mt.json   # 멀티턴 개발 세트
```

모델은 `LLM_BASE_URL`·`LLM_MODEL` 환경변수로 고릅니다. 시연 앱을 새 PC에 세우는 순서와 모델 등록은 [시연 앱 설치](docs/guides/시연앱_새PC_설치.md)에 있습니다.

## 데이터와 출처

본 프로젝트는 한국중부발전·기상청·한국전력거래소가 공개한 데이터를 활용하여, ㈜에임위드의 멘토링으로 수행한 경기AI멤버십 채용연계교육 PoC입니다.

교육 과정에서 배포받은 데이터 파일(00~05)은 이 저장소에 넣지 않았습니다. 실행하려면 받은 파일을 `data/provided/`에 복사합니다([안내](data/provided/README.md)). 없으면 그 데이터가 필요한 테스트는 건너뜁니다.
