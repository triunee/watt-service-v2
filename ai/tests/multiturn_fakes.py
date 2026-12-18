"""멀티턴 채점 테스트 공용: 합성 설비표·대화·각본대로 답하는 가짜 채점 대상."""

from watt_ai.eval.multiturn_accuracy.types import EvalConversation, ExpectedTurn, TurnReply
from watt_ai.eval.plan_accuracy.normalize import Normalizer
from watt_ai.eval.plan_accuracy.types import PlannedCall, Prediction
from watt_ai.ext.finetune.multiturn.state import ANSWER, CLARIFICATION
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo

TOOLS = registry.declarations()
INFOS = [
    FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", "가람본부", "지상형"),
    FacilityInfo("AA-X02", "가람 수상태양광", "", "가람본부", "수상형"),
]
NORMALIZER = Normalizer(TOOLS, INFOS)


def gen(month="2024-03", ids=("AA-X01",), tool="get_generation"):
    arguments = {"start_date": month, "end_date": month}
    return PlannedCall(tool, arguments | ({"facility_ids": list(ids)} if ids else {}))


def smp(month="2024-03"):
    return PlannedCall("get_smp", {"kind": "최대", "start_date": month, "end_date": month})


def refuse(reason="item_not_in_data"):
    return PlannedCall("refuse", {"reason": reason, "requested": "x"})


def expected(user, *calls, resolution="explicit", inherited=(), step="first"):
    kind = ANSWER if calls else CLARIFICATION
    return ExpectedTurn(user, step, kind, resolution, tuple(calls), tuple(inherited), {"from": user})


def conversation(kind, *turns, name="c1"):
    return EvalConversation(name, kind, tuple(turns))


def reply(*calls, source=None, content=""):
    source = source or ("tool_calls" if calls else "none")
    kind = CLARIFICATION if source == "none" else ANSWER
    return TurnReply(kind, Prediction(tuple(calls), 0.5, source, None, content), state={"own": len(calls)})


INHERIT_TALK = conversation(
    "facility_change",
    expected("첫 질문", gen()),
    expected("둘째는?", gen(ids=("AA-X02",)), resolution="inherit", inherited=("period", "metric")),
    expected("사월은?", gen("2024-04", ("AA-X02",)), resolution="inherit", inherited=("facility", "metric")),
)
CLARIFY_TALK = conversation(
    "clarify", expected("가격 질문", smp()), expected("거기 발전량은?", resolution="clarify"), name="c2"
)


class ScriptedAgent:
    """문장 → 응답 각본. 받은 이력을 남긴다."""

    def __init__(self, script):
        self.script = script
        self.seen = []

    def respond(self, history, user):
        self.seen.append((tuple(history), user))
        return self.script[user]
