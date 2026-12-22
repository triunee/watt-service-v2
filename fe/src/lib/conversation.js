// 대화 화면의 턴 묶음 판단(표시용 순수 함수). 카드 모양은 App(ask·askTurn)과 api/conversations.fromTurn 을 따른다.

const isTurn = (card) => card.kind != null; // 대화 API 로 보낸 카드에만 kind 가 있다(조건을 지정한 한 질문·되살린 답에는 없음)

// 앞 카드와 이어지지 않는 자리에 그을 구분선 글. 이어지면 null
export function breakLabel(prev, card) {
  if (!prev) return null;
  if (!isTurn(card)) return isTurn(prev) ? "따로 물은 질문 · 앞 대화와 이어지지 않아요" : null;
  const same = isTurn(prev) && (prev.conversationId ?? null) === (card.conversationId ?? null);
  return same ? null : "새 대화 · 앞의 설비와 기간을 이어받지 않아요";
}

// 이어 묻기 버튼 문구. 서버의 이어 묻기 어휘(watt_ai.core.dialogue.vocab)가 앞 기간의 길이와 상관없이 읽는 일반 표현만 둔다.
const FOLLOW_UPS = ["직전 기간이랑 비교하면?", "작년과 비교하면?", "이용률은?", "가장 높은 날은?"];

// 지금 대화의 최신 답에 수치가 있을 때만 보인다. 방금 물은 문구는 뺀다
export function followUps(latest, conversationId) {
  const ready = conversationId && latest?.conversationId === conversationId && latest.status === "done" && latest.answer?.figures?.length;
  return ready ? FOLLOW_UPS.filter((q) => q !== latest.question) : [];
}
