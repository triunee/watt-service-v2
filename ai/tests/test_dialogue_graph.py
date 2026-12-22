"""바깥 그래프(`agent.dialogue`): 해석 → 답하기 → 기억 / 되묻기. 가짜 단일 턴 답하기, 합성 설비마스터(LLM·데이터 없음)."""

from __future__ import annotations

from dialogue_fakes import NAMES, TABLE, gen, smp

from watt_ai.agent.dialogue import DialogueContext, respond
from watt_ai.agent.dialogue.routes import ANSWER_TURN, ASK_BACK, after_understand
from watt_ai.agent.service import AnswerError, AnswerRun


class FakeAnswer:
    """질문 → 정해 둔 호출. 받은 질문을 기록한다. 호출이 없으면 실패로 답한다."""

    def __init__(self, *plans):
        self.plans, self.asked = list(plans), []

    def __call__(self, query_id, question):
        self.asked.append(question)
        calls = self.plans.pop(0)
        if calls is None:
            raise AnswerError("no_calls", "합성 실패", "ambiguous", 8, trace={"plans": []})
        return AnswerRun({"status": "answered", "query_id": query_id}, {"plans": []}, None, tuple(calls))


def talk(answer, *texts):
    context, state, replies = DialogueContext(TABLE, NAMES, answer), None, []
    for index, text in enumerate(texts):
        result = respond(state, text, f"T{index}", context)
        state = result.state
        replies.append(result.reply)
    return state, replies


def test_first_turn_goes_through_and_slots_come_from_executed_calls():
    answer = FakeAnswer([gen("2024-05-01", "2024-05-31", "GA-PV01", aggregation="sum")])
    state, (reply,) = talk(answer, "합성 첫 질문")
    assert answer.asked == ["합성 첫 질문"] and reply["kind"] == "answer" and reply["reading"] == "pass_through"
    assert state["slots"]["facility_ids"] == ["GA-PV01"] and state["slots"]["shape"] == ["sum"]
    assert reply["final_calls"][0]["tool"] == "get_generation"


def test_follow_up_sends_the_rewritten_question_and_shows_interpretation():
    answer = FakeAnswer([gen("2024-05-01", "2024-05-31", "GA-PV01")], [gen("2024-05-01", "2024-05-31", "GA-PV02")])
    state, (_, reply) = talk(answer, "합성 첫 질문", "#2 쪽은요")
    assert answer.asked[1] == "가나 #2 태양광 2024년 5월 발전량 알려 주세요"
    assert reply["interpretation"].startswith("가나 #2 태양광 · 2024년 5월")
    assert reply["inherited"] == ["period", "metric"]
    assert state["slots"]["facility_ids"] == ["GA-PV02"] and len(state["turns"]) == 2


def test_clarification_does_not_call_the_answerer_and_the_choice_fills_it():
    answer = FakeAnswer([smp("2024-05-01", "2024-05-31")], [gen("2024-05-01", "2024-05-31", "GA-PV01")])
    state, (_, asked, chosen) = talk(answer, "합성 첫 질문", "거기 발전량은요", "가나 #1 태양광")
    assert asked["kind"] == "clarification" and asked["answer"] is None and asked["options"]
    assert len(answer.asked) == 2 and answer.asked[1] == "가나 #1 태양광 2024년 5월 발전량 알려 주세요"
    assert chosen["kind"] == "answer" and state["pending"] is None
    assert [t["kind"] for t in state["turns"]] == ["answer", "clarification", "answer"]


def test_first_question_pointing_at_nothing_is_asked_back_and_the_conversation_goes_on():
    answer = FakeAnswer([gen("2024-05-01", "2024-05-31", "GA-PV01")], [gen("2024-04-01", "2024-04-30", "GA-PV01")])
    state, (asked, chosen, after) = talk(answer, "거기 발전량은요?", "가나 #1 태양광", "전달은요")
    assert asked["kind"] == "clarification" and asked["options"] and asked["question"] is None
    assert answer.asked == ["가나 #1 태양광 발전량은요?", "가나 #1 태양광 2024년 4월 발전량 알려 주세요"]
    assert chosen["interpretation"] == "가나 #1 태양광 · 발전량 기준으로 이해했습니다." and after["kind"] == "answer"
    assert state["pending"] is None and "asked" not in state["slots"]


def test_failed_answer_keeps_the_previous_slots():
    answer = FakeAnswer([gen("2024-05-01", "2024-05-31", "GA-PV01")], None)
    state, (_, failed) = talk(answer, "합성 첫 질문", "#2 쪽은요")
    assert failed["error"]["code"] == "no_calls" and failed["answer"] is None
    assert state["slots"]["facility_ids"] == ["GA-PV01"]


def test_topic_change_drops_the_old_facility_so_a_reference_is_asked_back():
    answer = FakeAnswer([gen("2024-05-01", "2024-05-31", "GA-PV01")], [smp("2024-06-01", "2024-06-30")])
    state, replies = talk(answer, "합성 첫 질문", "2024년 6월 SMP 평균 알려줘", "거기 발전량은요")
    assert replies[1]["reading"] == "standalone" and state["slots"]["facility_ids"] == []
    assert replies[2]["kind"] == "clarification"


def test_weather_drill_down_keeps_the_facility():
    sunlight = gen("2024-05-01", "2024-05-31", tool="get_weather", metric="일사량", aggregation="sum")
    answer = FakeAnswer(
        [gen("2024-05-01", "2024-05-31", "GA-PV01")],
        [sunlight],
        [gen("2024-05-01", "2024-05-31", "GA-PV01", tool="get_capacity_factor")],
    )
    _, replies = talk(answer, "합성 첫 질문", "일사량은요", "거기 이용률은요")
    assert replies[2]["kind"] == "answer" and answer.asked[2].startswith("가나 #1 태양광 ")


def test_route_after_understand():
    assert after_understand({"reading": {"kind": "clarify"}}) == ASK_BACK
    assert after_understand({"reading": {"kind": "inherit"}}) == ANSWER_TURN


def test_grader_agent_rebuilds_state_from_gold_history_and_continues_its_own():
    from watt_ai.eval.multiturn_accuracy.dialogue_agent import DialogueAgent
    from watt_ai.eval.multiturn_accuracy.types import HistoryTurn
    from watt_ai.eval.plan_accuracy.types import PlannedCall

    answer = FakeAnswer([gen("2024-05-01", "2024-05-31", "GA-PV02")], [gen("2024-04-01", "2024-04-30", "GA-PV02")])
    agent = DialogueAgent(DialogueContext(TABLE, NAMES, answer))
    first = gen("2024-05-01", "2024-05-31", "GA-PV01")
    gold = HistoryTurn("합성 첫 질문", "answer", (PlannedCall(first.tool, dict(first.args)),), state={"정답": 1})
    reply = agent.respond([gold], "#2 쪽은요")
    assert answer.asked[0] == "가나 #2 태양광 2024년 5월 발전량 알려 주세요"
    assert reply.kind == "answer" and reply.prediction.calls[0].arguments["facility_ids"] == ["GA-PV02"]
    own = HistoryTurn("#2 쪽은요", "answer", reply.prediction.calls, state=reply.state)
    agent.respond([gold, own], "전달은요")
    assert answer.asked[1].startswith("가나 #2 태양광 2024년 4월")
