"""대화 상태 저장소: 체크포인터에 쓰고 다시 읽으면 같은 상태다. 대화(thread)끼리 섞이지 않는다. DB 없이 메모리 체크포인터로."""

from langgraph.checkpoint.memory import InMemorySaver

from watt_be.conversation_memory import CheckpointMemory

SLOTS = {"facilities": ["XA-PV01"], "period": ["2025-01-01", "2025-01-31"], "metric": "발전량"}


def test_save_then_load_round_trips_and_keeps_threads_apart():
    saver = InMemorySaver()
    memory = CheckpointMemory(saver)
    assert memory.load("c1") is None  # 아직 턴 없음

    first = {"slots": SLOTS, "pending": None, "turns": [{"user": "합성 1", "kind": "answer"}]}
    memory.save("c1", first)
    second = {"slots": SLOTS, "pending": {"metric": "발전량"}, "turns": [*first["turns"], {"user": "합성 2"}]}
    memory.save("c1", second)

    again = CheckpointMemory(saver)  # 다른 요청(새 그래프)에서 읽어도 같다
    assert again.load("c1") == second
    assert again.load("c2") is None
    assert len(list(saver.list({"configurable": {"thread_id": "c1"}}))) >= 2  # 턴마다 체크포인트가 쌓인다


def test_extra_keys_are_dropped_and_missing_ones_filled():
    memory = CheckpointMemory(InMemorySaver())
    memory.save("c1", {"slots": None, "turns": [], "utterance": "이번 문장"})
    assert memory.load("c1") == {"slots": None, "pending": None, "turns": []}
