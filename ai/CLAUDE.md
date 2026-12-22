# ai/ — watt_ai (담당: AI)

> 권장 모델: **Opus** (커널·흐름 제어·프롬프트·도구 정의). 공개 20건 실행·요약만 `/run-public`(Sonnet).

질의를 해석해 data의 계산 함수를 호출하고, 06 스키마 답을 만든다. **import 가능: `watt_contracts`, `watt_data`.**

## 구조

- `watt_ai.core` = **커널**: 도구 실행, 인자 검사, 답 조립, caveat 판정, 06 검증. 순수 계산·검증이라 LangChain·LangGraph·DB·웹 서버를 import 하지 않는다.
- `watt_ai.agent` = **흐름 제어와 LLM 호출**: 계획 → 실행 → 재계획 → 예비 경로 → 판정 → 조립 → 검증의 순서, 환경변수, 시각, 로그. 커널이 아니라서 LangChain·LangGraph를 쓸 수 있다. 부르는 방향은 `agent → core`뿐이다.
- **나누는 기준:** LLM·환경변수·시계·파일을 쓰거나 "다음에 무엇을 할지" 정하면 `agent`, 입력만으로 결과가 정해지면 `core`.
- 흐름은 LangGraph 그래프, LLM 호출은 `ChatOpenAI`, 설정은 `LLM_*` 하나이고, 검증이 끝난 답에 상세 설명(`detail_answer`) 노드가 붙는다. 바꾼 경과와 측정은 `docs/decisions/DEC-20261220-01`.
- 근거: `docs/decisions/DEC-20261218-01`. `infra/checks/architecture.toml`의 `[kernel]`·`[forbidden_literals]`가 검사한다.

| 위치 | 커널 | 내용 |
|---|---|---|
| `src/watt_ai/agent/cli.py` | X | `run_batch.py` 본체. 입출력만(입력 1줄 JSONL → 답 JSON 1개, 종료 코드·stderr JSON 계약). `answer`·`AnswerError`는 `service`에서 다시 내보낸다(백엔드 진입점) |
| `src/watt_ai/agent/service.py` | X | 조립: 제공 데이터·LLM 계획기(주)·규칙 계획기(예비)·인자 검증 → `pipeline.run`, 실패 → 종료 코드(3·5·6·7·8) |
| `src/watt_ai/core/planning/rules.py` | O | 규칙 기반 해석기(이전 `planner.py`). **P1부터 예비 경로**(LLM이 유효한 도구 계획을 못 낼 때만). 지원 기간은 `watt_data.query.selection`의 `SUPPORTED_START/END`를 쓴다 (DEC-20261027-03) |
| `src/watt_ai/core/hints.py` | O | 결정론적 헬퍼: 설비 별칭 → 설비 ID, 질문 속 기간 표현 → 시작·끝 날짜. 규칙 해석기와 LLM 힌트·인자 검증이 같이 쓴다 |
| `src/watt_ai/core/answers.py` | O | 계산 결과 → 06 스키마 답. 스키마·수치 추적·caveat 적용 검증 |
| `src/watt_ai/agent/config.py` | X | 환경변수(`LLM_*`)를 읽는 유일한 곳. 시연 앱과 평가 도구도 이 설정을 쓴다 |
| `src/watt_ai/ext/` | X | 확장(미세조정 데이터 `finetune`). core에서 import 금지 |
| `src/watt_ai/eval/` | X | 공개 20건 일괄 실행·변형 240건·멀티턴 채점(`multiturn_accuracy`)·재생 비교·누출 검사. core에서 import 금지 |
| `serving/embed/` | X | 임베딩 서버(KURE-v1, compose `work` profile). 문서 RAG를 하지 않아 지금 쓰는 기능이 없다 |

## agent 모듈 구조

```
watt_ai/agent/
├─ cli.py             입출력만: 입력 JSONL 파싱 → service.answer → 답 JSON 쓰기·종료 코드
├─ service.py         조립: Frames·계획기(LLM 주 + 규칙 예비)·인자 검증 → pipeline, PipelineError → 종료 코드
├─ pipeline.py        입구 `run`: 문맥을 만들어 그래프를 부르고, 마지막 상태를 답(PipelineRun)이나 PipelineError로 바꾼다. 흐름 규칙은 이 파일 머리말에 있다
├─ graph.py           노드를 갈림길로 잇는다(순서만)
├─ routes.py          갈림길: 상태만 보고 다음 노드를 고르는 순수 함수
├─ state.py           상태 `TurnState`(노드끼리 돌려 보는 값), 문맥 `TurnContext`(데이터·계획기·판정 함수·시계), 실패 `Failure`, `MAX_PLANS`
├─ nodes/             노드 하나 = 파일 하나. 바뀐 칸만 돌려준다
│  ├─ plan.py         LLM 계획과 바로잡기. 계획을 못 내면 `fallback_reason`
│  ├─ execute.py      인자 검사(첫 계획 `check`, 마지막 계획 `guard`) → 도구 실행 → 시도 기록
│  ├─ rules.py        예비 경로 1회: 규칙 계획 실행, 오류 호출을 대신하는지, 지적받은 `refuse` 복원
│  ├─ follow_up.py    후속 호출(`followup.py`)을 부르고 답에 쓸 호출을 정한다
│  ├─ compose.py      status·한계 판정 → 조건·설비 누락 차단 → 답 조립
│  ├─ validate.py     06 검증
│  ├─ detail.py       상세 설명(`detail_answer`): `LLM_DETAIL_MODEL` 지정 시만, 실패·검사 탈락은 설명만 비움
│  └─ attempt_checks.py  시도 기록에 남은 오류 판단(`execute`·`rules` 공용, 노드 아님)
├─ followup.py        결과 기반 후속 계획: 순위 결과를 이어받는 호출을 코드로 먼저 만들고, 안 되면 LLM에 한 번 더 묻는다
├─ planner.py         LLM 도구 계획(주 경로). 실패는 PlanUnavailable.reason = connection·timeout·bad_response·empty_plan
├─ timed.py           계획 LLM 호출 시간 측정 감싸개(`llm_latency_ms`)
├─ llm/client.py      `ChatOpenAI`로 OpenAI 호환 서버를 부른다(공급자 교체 = 어댑터 추가). 실패는 LLMError.reason = connection·timeout·bad_response. 자동 재전송·`OPENAI_*` 환경변수·LangSmith 추적은 막아 둔다
├─ llm/usage.py       쓰임새별(`plan`·`detail`) 토큰 수와 시간(`Trace.llm_usage` → `run.jsonl`·검증로그 `run_log`). 기록만, 실패한 호출은 세지 않는다
├─ llm/reply.py       `AIMessage` → 도구 호출 목록(순수 함수). 읽을 수 없는 호출이 하나라도 있으면 형식 불량
├─ detail.py          상세 설명 LLM 작성(`LLM_DETAIL_MODEL` 지정 시만, 비우면 끔, `max_tokens` 상한): 사실 목록 → 자리표시자 문장 → 커널 검사(`core.detail`) → 자리 채우기 → 06 재검증
├─ attempts.py        계획 시도 기록(Attempt·Trace, 추적 로그 재료)
├─ stage_timing.py    처리 단계 시간(도구·응답·검증·상세 설명, `Trace.timing` → 검증로그 L3). 기록만, `logs/`·답 JSON에는 넣지 않음
├─ block_reason.py    답을 내지 못한 사유(코드·문장, stderr·로그 공용). 예외 원문은 넣지 않는다
├─ runlog.py          logs/ JSONL(문항당 1줄, `<output>/logs/run.jsonl`). `cli`에서만 부른다
├─ dialogue/          바깥 그래프(멀티턴): understand → answer_turn → remember / clarify. 해석은 `core.dialogue`, 답은 안쪽 그래프(`answer_run`)를 함수로 한 번 부른다. 입구 `respond`(저장한 대화 상태 + 문장 → 새 상태 + 응답, 저장은 하지 않음)
│                     `graph.py`·`routes.py`·`state.py`·`nodes/`(노드 하나 = 파일 하나)·`service.py`(입구). 저장은 be(`lg` 체크포인터)가 한다. 결정은 `docs/decisions/DEC-20261220-02`
└─ config.py          환경변수
```

```
시작 → plan → execute → follow_up → compose → validate → detail → 끝
         │ ↖재계획┘ │                  ↑
         └───→ rules(예비 경로) ────────┘        execute·rules·compose·validate는 실패하면 바로 끝
```

- **노드를 고칠 때:** 상태를 직접 바꾸지 않고 바뀐 칸만 돌려준다. `attempts`만 쌓이므로 이번 시도 하나만 담는다.
- **실패는 던지지 않는다.** `failure` 칸에 `Failure`를 적으면 갈림길이 끝으로 보낸다. 예외로 던지면 시도 기록이 사라진다.
- 데이터·LLM·시계는 상태가 아니라 문맥에 둔다. 새 노드는 `nodes/<이름>.py` 1개 + `graph.py`에 잇는 줄 + `tests/test_node_<이름>.py`.
- LangSmith 추적은 `run`이 끈다. 질문이 외부로 나가지 않게 하려는 것이니 켜지 않는다.

## core 모듈 구조

```
watt_ai/core/
├─ count_check.py   실행 후 판정: 최종 계획이 "N기" 설비를 다 계산했는지(빠지면 차단)
├─ condition_gap.py 실행 후 판정: 예비 경로가 질문의 조건("5mm 이상인 날")을 빠뜨렸는지(빠지면 차단)
├─ substitution.py   예비 경로 대체 판정: 규칙 호출이 오류 호출의 요청 부분(도구·지표·기간·설비)을 전부 대신하는지
├─ hints.py          결정론적 헬퍼: 설비 별칭 → ID 후보, "N기" 해석
├─ hints_period.py   결정론적 헬퍼: 기간 파싱
├─ planning/
│  ├─ base.py        Planner Protocol, ToolCall 타입
│  ├─ arg_check.py   LLM 계획 인자 검증(힌트와 어긋난 설비·기간·본부 범위, 힌트와 어긋난 refuse만 계획). 재계획 기회가 남은 LLM 계획에만, 지적만으로 차단하지 않음
│  ├─ condition_check.py 모델이 지어낸 조건 찾기(질문에 없는 기준값, 지표 범위로 나올 수 없는 조건). 나올 수 없는 조건은 마지막 계획에서도 막고 예비 경로로 보낸다
│  ├─ tool_defs.py   LLM 도구 정의 = registry.declarations() 복사본(구현된 도구만)
│  ├─ rules.py       규칙 해석기(예비 경로, 이전 planner.py)
│  ├─ scope_vocab.py 범위 밖 어휘 한 곳(규칙 해석기·인자 검증·학습 데이터 생성 공용)
│  └─ rules_plan.py  규칙 해석 결과 → 도구 호출 계획(`RulesPlanner`, 지표 → 도구 표 `BUILDERS`)
├─ execution.py      ToolCall → watt_data.query 레지스트리 실행
├─ assembly.py       ToolResult 병합 → 06 답(figures·evidence·status)
├─ derived.py        파생 차·비율 figure(같은 종류 호출 정확히 2개, 계산은 data 순수 함수)
├─ contribution.py   기여 분석 figure(월별 시계열 정산액·발전량·SMP 각 1개, 계산은 data 순수 함수)
├─ figures.py        figure 한 줄 타입
├─ summary.py        템플릿 3문장 요약(status별 문장 구성)
├─ summary_basis.py  요약의 계산 기준 절(산식·누락/포함 설비·조건·관측 기준·도구 안내)
├─ summary_format.py 요약 표시 형식(단위별 자릿수·쉼표·기간 표기)
├─ dialogue/         멀티턴 커널(`slots` 답을 만든 호출 → 설비·기간·지표·모양 칸, `mentions` 이번 문장이 말한 칸, `reading` 턴 해석: 원문 그대로·주제 전환·되묻기(첫 질문의 지시어 포함, `DEC-20261223-01`)·물려받기·후보 모두, `rewrite` 단일 턴 질문과 해석 표시, `periods` 상대 기간, `vocab` 이어 묻기 어휘). 순수 함수
├─ detail/           상세 설명 커널(`facts` 사실 목록·대소 관계, `text` 문장 읽기·자리 채우기·조사 보정, `words` 어휘, `rules` 검사 규칙, `gate` 입구). 순수 함수
├─ narration.py      이전 요약 서술 숫자 가림·복원(보관용). 순수 함수
├─ refusal_text.py   거부 사유·대안 문장(제공 데이터 메타정보에서만)
├─ answers.py        06 검증 진입점(스키마·수치 추적·caveat 일관성 묶음)
├─ trace.py          요약 숫자 추적(계산 수치 반올림 일치·기간/설비는 요청 인자·evidence·데이터 기간)
├─ caveat_check.py   caveat 일관성(status·figures와 모순, 판정기 caveat와 일치)
├─ validation_context.py  요청 인자·Frames에서 추적 재료(TraceContext) 조립
└─ prompts/          plan_v1.md 등(버전 관리)
```

## 규칙

- **core는 숫자를 만들지 않는다.** 숫자는 `watt_data.query` 결과에서만 온다. LLM이 쓴 문장 속 숫자는 `figures`에 있는 값이어야 한다(`answers.py`가 검사).
- **요약은 템플릿, 상세 설명은 LLM.** `answer_summary`는 LLM이 다듬지 않는다. `detail_answer`의 숫자 자리는 코드가 채우고, 값과 항목 이름의 짝과 증감·대소 표현을 검사한다. 검사에 걸리면 상세 설명만 비운다(DEC-20261218-01, DEC-20261220-01).
- **질의 문구·ID 분기 금지.** 설비명은 00 설비마스터에서, 기간·지표 어휘는 일반 규칙으로 해석한다. 특정 공개 질문에 맞춘 정규식·예외 처리를 넣지 않는다.
- LLM 호출은 `agent`에서만, `agent/config.py`가 읽은 환경변수로만 한다. 프롬프트는 버전을 붙여 `core/prompts/`에 두고 `meta.prompt_version`에 기록한다.
- **도구 선언과 계획 프롬프트 `plan_v2`는 고정이다.** 바꾸면 학습 데이터와 평가셋을 다시 만들어야 한다.
- "질문 1개 → 06 답 1개" 일괄 실행 입구(`run_batch.py`)를 유지한다. `run_public`·`make score`가 쓴다.
- 커널이나 흐름 제어를 바꾸면 `uv run python -m watt_ai.eval.run_public --report out/public.json`으로 공개 20건을 돌려 분포를 PR에 적는다. 문항별 로그는 리포트 옆 `out/public.run.jsonl`에 모인다.
- 대화(`core.dialogue`·`agent.dialogue`)를 바꾸면 멀티턴 개발용 세트로 잰다: `python -m watt_ai.eval.multiturn_accuracy run --data out/multiturn_dev_v2 --agent dialogue --label … --out …`. 유형별 점수와 원인 분류만 보고, 틀린 문장 원문을 보고 이어 묻기 어휘를 더하지 않는다. 봉인 세트 `multiturn_final_v2`는 최종 보고 때 한 번만 돌린다.
- 답이 바뀌면 안 되는 구조 변경은 재생 비교로 확인한다: 바꾸기 전과 후에 `python -m watt_ai.eval.replay run --plans <저장한 계획…> --out …`을 돌리고 `compare`로 맞춘다. 모델을 부르지 않아 1분 안에 끝난다. 재생이 지나지 않는 갈래는 `eval/replay/recorded.py`에 적혀 있다.
- 공개 질문 원문·정답을 테스트 기대값으로 쓰지 않는다. 테스트는 합성 질의(패러프레이즈)와 독립 계산으로 만든다. `eval/leakage.py`가 검사한다.

## 작업 절차

**도구 연결·질의 해석 변경**
1. 필요한 계산이 `watt_data.query`에 없으면 data 담당에게 요청한다(ai에서 직접 계산하지 않는다).
2. 도구 정의(이름·인자 스키마·설명)와 질의 → 도구 계획을 `core/`에 둔다. 복합 질의는 도구를 여러 번 부르고 figures·evidence를 합친다.
3. 모델은 `LLM_MODEL` 하나로 고른다(`config.llm_settings()`). 프롬프트 파일은 `core/prompts/<이름>_v<번호>.md`, 바꾸면 버전을 올린다.
4. 합성 패러프레이즈 테스트(공개 질문 원문 금지)를 추가하고 `make check`.
5. `/run-public`으로 공개 20건 분포·오류·응답시간을 PR에 적는다. 커널·흐름 제어 PR은 `rule-auditor`로 불변 규칙 점검, 수치가 바뀌었으면 `data-verifier`로 재계산 대조.

**모델 비교**: 같은 커밋·같은 프롬프트로 모델만 바꿔 `run_public`을 돌리고 정확도·한계·거부·스키마 통과·평균 응답시간을 한 표로 남긴다. 표는 `make score REPORTS="out/public-a.json out/public-b.json"`로 만든다. 모델은 리포트의 `recorded_models`(응답에 기록된 값)로 확인하고, `single_version`이 거짓이거나 비교 불가로 나온 리포트는 비교에 쓰지 않는다.
