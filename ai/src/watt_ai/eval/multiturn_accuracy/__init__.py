"""멀티턴 계획 정확도 평가. `ext.finetune.multiturn`이 만든 평가셋을 두 방식으로 채점하고 유형별 표를 낸다.

    python -m watt_ai.eval.multiturn_accuracy run --data out/multiturn_dev --profile <모델 프로필> --label <이름> --out <run.json>
    python -m watt_ai.eval.multiturn_accuracy report <run.json>... --out <report.md>

- gold(정답 이력): 앞 턴에 정답 계획을 이력으로 넣고 두 번째 턴부터 한 턴씩 채점한다(물려받기 실력)
- rollout(처음부터 끝까지): 첫 턴부터 풀고 자기 출력이 다음 턴의 이력이 된다(서비스 결과)

호출 비교·정규화는 단일 턴 `plan_accuracy`를 그대로 쓴다. 채점 대상은 `TurnAgent`(types.py) 하나로 부르므로
모델에 메시지를 넘기는 방식(`model_agent.py`)과 앞으로 만들 에이전트를 같은 채점기로 잰다.
"""
