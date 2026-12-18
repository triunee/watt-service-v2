import { ERROR_TEXT, failedLabel } from "../lib/labels.js";

// 답을 만들지 못한 카드의 배지·문구. waitMessage 가 있으면(질문이 몰려 서버가 429 로 돌려보냄) 오류가 아니라 대기로 보인다.
export function FailedChip({ card }) {
  return <span className={`w-chip${card.waitMessage ? "" : " w-chip--failed"}`}>{failedLabel(card)}</span>;
}

export function FailedNote({ card }) {
  return (
    <p className="qa-answer__note">
      {card.waitMessage ?? `시스템 문제로 답을 만들지 못했어요. 잠시 뒤 다시 질문해 주세요. (${ERROR_TEXT[card.errorCode] ?? ERROR_TEXT.other_error})`}
    </p>
  );
}
