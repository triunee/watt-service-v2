"""턴 하나 채점. 답하는 턴은 단일 턴 `plan_accuracy.scoring.score`를 그대로 쓰고, 되묻기 턴만 여기서 판정한다."""

from __future__ import annotations

from dataclasses import dataclass, field

from watt_ai.eval.plan_accuracy.normalize import Normalizer
from watt_ai.eval.plan_accuracy.scoring import PRIMARY, REFUSE, score
from watt_ai.eval.plan_accuracy.types import EvalItem
from watt_ai.ext.finetune.multiturn.state import CLARIFICATION

from .slots import inherited_match
from .types import EvalConversation, ExpectedTurn, TurnReply

RULES = (
    "답하는 턴의 도구·인자 비교는 단일 턴 plan_accuracy와 같다",
    "되묻기 턴은 도구 호출이 없는 응답만 정답이다. 깨진 호출과 요청 오류는 오답이다(strict·lenient 같음)",
    "모델 직접 호출에서는 도구 호출이 없는 응답을 되묻기로 본다. 본문 내용은 판정하지 않는다",
    "물려받기는 정답에 적힌 칸만 본다. 칸 값은 정규화한 호출에서 뽑고 호출을 몇 개로 나눴는지는 보지 않는다",
    "지나친 되묻기 = 앞 턴으로 하나로 풀리는 턴(inherit)인데 되물음",
    "조용한 추측 = 되물어야 하는 턴인데 거부가 아닌 도구를 부름(설비를 고른 경우·전체로 본 경우·설비 없는 도구)",
)
ASKED, GUESS_FACILITY, GUESS_ALL, GUESS_OTHER = "asked_back", "guess_facility", "guess_all", "guess_other"
REFUSED, BROKEN, ERROR = "refused", "no_valid_reply", "error"
GUESSES = (GUESS_FACILITY, GUESS_ALL, GUESS_OTHER)


@dataclass(frozen=True)
class TurnScore:
    conversation: EvalConversation
    index: int
    reply: TurnReply
    tool_match: bool
    args_exact: bool
    inherited: dict[str, bool] = field(default_factory=dict)
    arg_mismatch: tuple[str, ...] = ()
    clarify_outcome: str | None = None  # 되묻기 턴에서만

    @property
    def expected(self) -> ExpectedTurn:
        return self.conversation.turns[self.index]

    @property
    def asked_back(self) -> bool:
        return self.reply.kind == CLARIFICATION


def score_turn(
    conversation: EvalConversation, index: int, reply: TurnReply, normalizer: Normalizer, criterion: str = PRIMARY
) -> TurnScore:
    expected = conversation.turns[index]
    if expected.kind == CLARIFICATION:
        outcome = _clarify_outcome(reply, normalizer)
        correct = outcome == ASKED
        return TurnScore(conversation, index, reply, correct, correct, clarify_outcome=outcome)
    base = score(EvalItem(index, "", expected.user, expected.calls), reply.prediction, normalizer, criterion)
    inherited = inherited_match(base.calls, expected.calls, expected.inherited, normalizer)
    return TurnScore(
        conversation, index, reply, bool(base.tool_match), bool(base.args_exact), inherited, base.arg_mismatch
    )


def _clarify_outcome(reply: TurnReply, normalizer: Normalizer) -> str:
    if reply.kind == CLARIFICATION:
        return ASKED
    if reply.prediction.parse_source == "error":
        return ERROR
    calls = [c for c in reply.prediction.calls if c.name != REFUSE]
    if not calls:
        return REFUSED if reply.prediction.calls else BROKEN
    if any(c.arguments.get("facility_ids") for c in calls):
        return GUESS_FACILITY
    takes_facility = any("facility_ids" in dict(normalizer.key(c)[1]) for c in calls)
    return GUESS_ALL if takes_facility else GUESS_OTHER
