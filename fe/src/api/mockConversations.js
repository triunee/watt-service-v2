// 대화 API 목업(VITE_USE_MOCK). 새로고침 복원을 볼 수 있게 sessionStorage 에 둔다. 응답 모양은 be TurnResult·ConversationDetail 과 같다.
// 화면 확인용 낱말: "몰림"(429 busy) · "자주"(429 rate_limited) · "한도"(409 conversation_full) · "꺼짐"(503 conversation_disabled)
// · "끊김"(503 conversation_unavailable) · "처리중"(409 turn_in_progress) · "오류"(200 + error). "거기"·"그 설비"는 앞 턴에 설비가 없으면 되묻는다.
import { ApiError } from "./client.js";
import { mockAnswer, mockLogs, mockQueries, sleep } from "./mock.js";

const KEY = "watt_mock_conversations";
const MAX_TURNS = 20;
const load = () => { try { return JSON.parse(sessionStorage.getItem(KEY)) ?? {}; } catch { return {}; } };
const save = (all) => { try { sessionStorage.setItem(KEY, JSON.stringify(all)); } catch { /* 이번 화면에서만 남음 */ } };
const FACILITY_WORDS = ["보령", "신보령", "#"];
const OPTIONS = [
  { label: "보령 #1 태양광", reply: "보령 #1 태양광" },
  { label: "보령 #2 태양광", reply: "보령 #2 태양광" },
  { label: "신보령 #1 태양광", reply: "신보령 #1 태양광" },
];
const now = () => new Date().toISOString();

function failIfAsked(question) {
  if (question.includes("몰림")) throw new ApiError(429, "busy", "질문 몰림", { retry_after_s: null });
  if (question.includes("자주")) throw new ApiError(429, "rate_limited", "요청 속도 초과", { retry_after_s: 30 });
  if (question.includes("꺼짐")) throw new ApiError(503, "conversation_disabled", "대화 꺼짐");
  if (question.includes("처리중")) throw new ApiError(409, "turn_in_progress", "앞 턴 처리 중");
  if (question.includes("끊김")) throw new ApiError(503, "conversation_unavailable", "대화 저장소 연결 실패");
}

function answerTurn(convo, question, index) {
  const queryId = `${convo.id}-t${index}`;
  const base = { conversation_id: convo.id, turn_index: index, history_id: index, query_id: queryId, question, options: [], clarification: null, elapsed_ms: 1200, created_at: now() };
  if (question.includes("오류")) {
    return { ...base, kind: "answer", rewritten_question: question, interpretation: null, answer: null, error: { error_code: "llm_unavailable", message: "모델 연결 실패" } };
  }
  const answer = mockAnswer(question, queryId, null);
  answer.detail_answer = answer.status === "refused" ? null
    : "질의 해석: 앞 대화의 조건을 이어받아 해당 기간 전체 설비의 발전량을 집계했어요.\n핵심 수치: 발전량 합계 1,938,887 kWh.\n데이터 한계: 답 카드의 데이터 한계를 함께 확인해 주세요.";
  const inherit = index > 1 && !FACILITY_WORDS.some((w) => question.includes(w)) ? "앞 대화의 설비·기간을 이어받아 이해했습니다(목업)" : null;
  mockLogs.record({ queryId, question, scope: null, state: "done", answer });
  mockQueries.save({ queryId, question, scope: null, state: "done", answer, stored: true });
  return { ...base, kind: "answer", rewritten_question: question, interpretation: inherit, answer, error: null };
}

export const mockConversations = {
  async create() {
    await sleep(150);
    const id = `mock-c${Date.now()}`;
    save({ ...load(), [id]: { id, created_at: now(), facility: false, pending: false, turns: [] } });
    return id;
  },
  async get(id) {
    await sleep(250);
    const convo = load()[id];
    if (!convo) throw new ApiError(404, "not_found", "대화 없음");
    return { conversation_id: id, created_at: convo.created_at, updated_at: convo.turns.at(-1)?.created_at ?? convo.created_at, turn_count: convo.turns.length, turns: convo.turns };
  },
  async turn(id, question, signal) {
    await sleep(1200, signal);
    const all = load();
    const convo = all[id];
    if (!convo) throw new ApiError(404, "not_found", "대화 없음");
    failIfAsked(question);
    if (question.includes("한도") || convo.turns.length >= MAX_TURNS) throw new ApiError(409, "conversation_full", "턴 상한");
    const index = convo.turns.length + 1;
    const pointsBack = ["거기", "그 설비"].some((w) => question.includes(w));
    const named = FACILITY_WORDS.some((w) => question.includes(w));
    let turn;
    if (pointsBack && !convo.facility && !named) {
      turn = { conversation_id: id, turn_index: index, history_id: index, query_id: `${id}-t${index}`, kind: "clarification", question, rewritten_question: null, interpretation: null, answer: null, error: null, clarification: "어느 설비를 말씀하시는 건가요?", options: OPTIONS, elapsed_ms: 40, created_at: now() };
      convo.pending = true;
    } else {
      turn = answerTurn(convo, question, index);
      if (named) convo.facility = true;
      convo.pending = false;
    }
    convo.turns.push(turn);
    save(all);
    return turn;
  },
};
