// 대화(멀티턴) API 호출 층. 형식은 contracts/api/openapi.json 의 /api/conversations… 3개(TurnResult·ConversationDetail)를 따른다.
// 턴 결과는 질문 카드(QuestionCard)가 그리는 모양으로 바꾼다. 화면은 숫자를 만들지 않고 06 답을 그대로 넘긴다.
// 오류는 HTTP 상태가 아니라 error_code 로만 나눈다(아직 없는 코드가 와도 화면이 깨지지 않게 일반 실패로 떨어진다).
import { ApiError, request } from "./client.js";
import { mockConversations } from "./mockConversations.js";
import { CLIENT_TIMEOUT_MS, IS_MOCK } from "./queries.js";
import { isVerified } from "../lib/labels.js";

// POST /api/conversations → 대화 ID
export async function createConversation() {
  if (IS_MOCK) return mockConversations.create();
  const res = await request("POST", "/conversations");
  return res.conversation_id;
}

// GET /api/conversations/{id} → 턴 카드 목록(오래된 것부터). 없는 대화(남의 대화 포함)는 ApiError(404)
export async function getConversation(conversationId) {
  const res = IS_MOCK ? await mockConversations.get(conversationId)
    : await request("GET", `/conversations/${encodeURIComponent(conversationId)}`);
  return (res.turns ?? []).map(fromTurn);
}

// POST /api/conversations/{id}/turns → 턴 카드 조각. 실패도 카드 조각으로 돌려준다(throw 하지 않음)
export async function sendTurn(conversationId, question) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), CLIENT_TIMEOUT_MS);
  try {
    const res = IS_MOCK ? await mockConversations.turn(conversationId, question, controller.signal)
      : await request("POST", `/conversations/${encodeURIComponent(conversationId)}/turns`, { body: { question }, signal: controller.signal });
    return fromTurn(res);
  } catch (e) {
    return turnFailure(e);
  } finally {
    clearTimeout(timer);
  }
}

// TurnResult → 카드 조각. turnNote = 해석 표시 줄(be interpretation). 06 답 안의 interpretation(추정 해석)과 다른 칸이다.
// stored = GET /queries/{query_id} 로 다시 읽을 수 있음(답 턴만. 되묻기 턴은 답이 없다)
export function fromTurn(t) {
  const base = {
    id: `t-${t.conversation_id}-${t.turn_index}`,
    conversationId: t.conversation_id,
    turnIndex: t.turn_index,
    queryId: t.query_id,
    question: t.question,
    kind: t.kind,
    turnNote: t.interpretation ?? null,
    elapsedMs: t.elapsed_ms ?? null,
    stored: t.kind === "answer",
  };
  if (t.kind === "clarification") {
    return { ...base, status: "clarification", clarification: t.clarification ?? "", options: t.options ?? [] };
  }
  if (t.error || !t.answer) return { ...base, status: "failed", errorCode: t.error?.error_code ?? "other_error" };
  if (!isVerified(t.answer)) return { ...base, status: "blocked", reason: (t.answer.validation?.rule_errors ?? []).join(", ") };
  return { ...base, status: "done", answer: t.answer };
}

// 대화 API 오류 → 실패 카드 조각.
// convo: "gone"(대화 없음·턴 상한 → 새 대화 안내) | "off"(대화 기능을 쓸 수 없음 → 한 질문으로 묻기 안내) | undefined
// waitMessage 가 있으면 오류가 아니라 대기로 보인다(FailedNote)
const RETRY_TEXT = (s) => (s ? `${s}초 뒤` : "잠시 뒤");
const NOTICE = {
  not_found: { convo: "gone", notice: "이 대화를 찾을 수 없어요. 새 대화로 다시 질문해 주세요." },
  conversation_full: { convo: "gone", notice: "이 대화는 질문 수 한도에 닿았어요. 새 대화로 이어서 질문해 주세요." },
  conversation_disabled: { convo: "off", notice: "지금은 이어서 묻기(대화)를 쓸 수 없어요. 한 질문씩은 물어볼 수 있어요." },
  conversation_unavailable: { convo: "off", notice: "대화 기록에 잠시 연결할 수 없어요. 잠시 뒤 다시 시도하거나 한 질문으로 물어봐 주세요." },
};
export function turnFailure(e) {
  if (e?.name === "AbortError") return { status: "failed", errorCode: "timeout" };
  if (!(e instanceof ApiError)) return { status: "failed", errorCode: "other_error" };
  const code = e.status === 404 ? "not_found" : e.code;
  if (NOTICE[code]) return { status: "failed", errorCode: code, ...NOTICE[code] };
  if (e.status === 429 || code === "busy" || code === "rate_limited") {
    const wait = Number(e.detail?.retry_after_s) || null;
    const waitMessage = code === "rate_limited" ? `질문을 너무 자주 보냈어요. ${RETRY_TEXT(wait)} 다시 질문해 주세요.`
      : code === "busy" ? `지금 다른 질문의 답을 만들고 있어요. ${RETRY_TEXT(wait)} 다시 질문해 주세요.`
        : e.detail?.message || `질문이 몰려 있어요. ${RETRY_TEXT(wait)} 다시 질문해 주세요.`;
    return { status: "failed", errorCode: code, waitMessage, retryAfterS: wait };
  }
  return { status: "failed", errorCode: code ?? "other_error" };
}
