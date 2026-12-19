"""도구 계획 정확도 평가(파인튜닝 전후·모델 비교). 모델은 `LLM_*` 환경변수로 고르고, 답을 만드는 흐름은 지나지 않는다.

    python -m watt_ai.eval.plan_accuracy run --dataset synthetic --data out/finetune --label <이름> --out <run.json>
    python -m watt_ai.eval.plan_accuracy run --dataset public --data out/finetune --label <이름> --out <run.json>
    python -m watt_ai.eval.plan_accuracy compare <run.json>... --out <compare.md>

공개 질문은 평가 전용이다(정답 도구 호출이 없어 스키마 유효·거부 여부·응답시간만 본다).
"""
