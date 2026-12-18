# WATT? — 보령·신보령 태양광 근거형 질의응답 Agent

태양광 설비의 과거 일별 발전량·기상·SMP 데이터만 근거로, 현업 담당자의 자연어 질문에 **수치·근거·데이터 한계**를 밝혀 답하는 Agent입니다.
경기AI멤버십 채용연계교육에서 5인 팀으로 수행한 PoC이며, 이 저장소는 팀 저장소의 커밋 이력을 그대로 이어받아 개발하는 개인 저장소입니다.
[`poc-final`](https://github.com/triunee/watt-service-v2/tree/poc-final) 태그(2026-11-04)까지가 팀 작업이고, 그 뒤 커밋이 개인 작업입니다. PR과 리뷰 기록은 팀 원본 저장소 [WATT-TF/watt-service](https://github.com/WATT-TF/watt-service)에 있습니다.

<!-- 화면 캡처: 질문하기 → 상세 답변 → 운영보고서 -->

## 핵심 설계

- **숫자는 코드가 계산합니다.** LLM은 질문을 해석해 어떤 조회 도구를 어떤 인자로 부를지만 정하고, 합계·평균·순위·이용률 같은 수치는 계산 함수가 냅니다.
- **없는 수치는 만들지 않습니다.** 데이터가 없거나 범위를 벗어나면 `partial`·`refused`와 함께 데이터 한계 코드(caveat)를 붙입니다.
- **모든 답은 스키마 검증을 통과해야 출력됩니다.** 검증에 실패하면 답을 내지 않고 오류로 알립니다.
- **LLM이 실패해도 답합니다.** 연결 실패·시간 초과·잘못된 응답이면 규칙 기반 해석기로 한 번 다시 답하고, 그 사유를 실행 로그에 남깁니다.
- **영역을 패키지로 나눴습니다.** `contracts ← data ← ai ← be` 방향으로만 import 하고, 역방향 import·모듈 크기·제공 데이터 커밋은 CI의 자체 검사(`infra/checks/`)가 막습니다.

```mermaid
flowchart LR
    U[사용자] --> FE[fe<br/>React + Vite]
    FE -->|HTTP / OpenAPI| BE[be<br/>FastAPI]
    BE --> AI[ai.core<br/>질의 해석 · 답 조립 · 검증]
    AI -->|도구 계획| LLM[(LLM<br/>Ollama)]
    AI --> DQ[data.query<br/>조회 · 계산 함수]
    DQ --> CSV[(제공 데이터<br/>CSV)]
    AI --> C[contracts<br/>답변 스키마 · 코드표]
    BE --> PG[(PostgreSQL<br/>이력 · 문서 · 알림)]
```

## 기능

| 화면 | 내용 |
|---|---|
| 질문하기 · 상세 답변 | 자연어 질문 → 수치표, 근거(파일·조건·행 수), 데이터 한계, 3문장 요약 |
| 이력 · 검증 로그 | 질문별 답 상태, 도구 호출 기록, 단계별 소요 시간 |
| 알림 | 발전량 행 누락, 단위 보정 구간, 효율 저하일(원인 미확인) 목록·상세, 전후 기간·같은 날 다른 설비 비교 |
| 운영보고서 | 주간·월간 보고서(주간은 자동 생성), HTML·PDF·HWPX 출력, 추정 정산액(주간 SMP 기준 근사) |
| 보관함 | 답변·알림 스크랩과 보고서 관리 |
| 계정 | 회원가입·로그인(세션), 로그인 시도 제한 |

## 결과

[`poc-final`](https://github.com/triunee/watt-service-v2/tree/poc-final) 태그(팀 PoC) 기준 결과입니다. 그 뒤 개인 작업은 반영하지 않았습니다.
팀 자체 채점기(`make score`)로 제공된 필수 시나리오 13건을 쟀습니다(2026-11-04, RTX 4060 Laptop 8GB, Ollama).

| 항목 | 결과 |
|---|---|
| 수치 정확 | 11건 중 11건 |
| 데이터 한계 명시 | 10건 중 10건 |
| 거부해야 할 질문 거부 | 2건 중 2건 |
| 스키마 1차 통과 | 13건 중 13건 |
| 평균 응답 시간 | 9.38초 |

- 도구 계획 모델: Mistral-Nemo 12B를 LoRA로 미세조정해 GGUF Q4_K_M으로 변환한 모델. 후보 9개를 같은 조건에서 비교해 골랐습니다([모델 선정 기록](docs/decisions/DEC-20261102-02-비교-모델-선정.md)).
- 답 요약: 채점용은 코드 템플릿, 시연 앱은 작은 서술 모델(Gemma 4 E2B)을 씁니다. 서술 문장에서 수치를 가리고 다시 검사해, 하나라도 어긋나면 템플릿 문장으로 되돌립니다([결정 기록](docs/decisions/DEC-20261103-02-LLM-서술-대-템플릿-채택.md)).

## 내 역할: 백엔드 · 인프라

- **백엔드(FastAPI):** 질문하기·이력·보관함·검증 로그·알림·운영보고서 API, 세션 로그인과 시도 제한, Agent 연결(LLM 실패 시 규칙 해석기로 대체)과 실행 기록
- **운영보고서:** 주간 보고서 생성·저장·자동 생성, HTML·PDF 출력 API
- **데이터베이스:** PostgreSQL 역할·스키마 설계와 최소 권한(앱·적재·읽기 전용·리플레이 계정 분리), 권한 점검 스크립트
- **개발 환경 · 협업:** Docker Compose 시연 앱 구성, 팀 공용 개발 서버(SSH 터널) 설계, PR·병합 Discord 알림(GitHub Actions)

팀 구성: 데이터 1 · AI 2 · 백엔드·인프라 1 · 프런트엔드 1. PoC 때 협업 방식(브랜치·PR 규칙, 코드 오너 리뷰)은 [`poc-final`의 CLAUDE.md](https://github.com/triunee/watt-service-v2/blob/poc-final/CLAUDE.md)에, 결정 기록은 [docs/decisions/](docs/decisions/)에 있고, 실제 PR과 리뷰 기록은 [팀 저장소](https://github.com/WATT-TF/watt-service/pulls?q=is%3Apr)에서 볼 수 있습니다.

## 기술 스택

Python 3.12 · uv workspace · FastAPI · PostgreSQL · React · Vite · Ollama · LoRA(PEFT) · Docker Compose · GitHub Actions

## 저장소 구조

| 폴더 | 내용 |
|---|---|
| `contracts/` | 영역 간 계약: 답변 스키마, 공용 코드표, 운영보고서 본문 스키마, OpenAPI |
| `data/` | 제공 데이터 로더, 조회·계산 함수, 근거표·알림 생성, ETL·DB 스키마 |
| `ai/` | `core` 채점 경로(질의 해석·답 조립·검증), `ext` 확장 경로, `eval` 평가 도구, `finetune` 미세조정 |
| `be/` | FastAPI 백엔드 |
| `fe/` | React 프런트엔드 |
| `infra/` | DB 초기화·권한, 점검 스크립트, 영역 경계·위생 검사 |
| `docs/` | 결정 기록(`decisions/`), 안내(`guides/`) |

## 실행

```bash
uv sync --all-packages     # 전체 개발 환경
make check                 # 경계·위생 검사 + ruff + pytest
make api                   # 백엔드 개발 서버 (FastAPI, :8000)
make web                   # 화면 개발 서버 (Vite, :5173) — 먼저 npm --prefix fe install
make up                    # 시연 앱 전체(docker): api·web·postgres·minio
```

질문 1건을 실행하는 방법과 모델 구성은 [평가자 실행 방법](docs/guides/평가자_실행_방법.md), 시연 앱을 새 PC에 세우는 순서는 [시연 앱 설치](docs/guides/시연앱_새PC_설치.md)에 있습니다.

## 데이터와 출처

본 프로젝트는 한국중부발전·기상청·한국전력거래소가 공개한 데이터를 활용하여, ㈜에임위드의 멘토링으로 수행한 경기AI멤버십 채용연계교육 PoC입니다.

교육 과정에서 배포받은 데이터 파일(00~05)은 이 저장소에 넣지 않았습니다. 실행하려면 받은 파일을 `data/provided/`에 복사합니다([안내](data/provided/README.md)). 없으면 그 데이터가 필요한 테스트는 건너뜁니다.
