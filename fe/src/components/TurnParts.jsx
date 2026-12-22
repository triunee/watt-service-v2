import { CornerDownRight, MessageCircleQuestion, RotateCcw } from "lucide-react";

import { highlightParts } from "../lib/answerParts.js";

// 대화(멀티턴) 턴 조각. 문장은 be 가 준 그대로 보이고 화면은 숫자를 만들지 않는다.

// 해석 표시 줄(be interpretation): 이어 묻기를 코드가 어떤 조건으로 읽었는지. 앞 대화에서 이어받지 않은 턴은 null 이라 그리지 않는다
export function TurnNote({ text }) {
  if (!text) return null;
  return (
    <p className="qa-turnnote">
      <CornerDownRight size={15} aria-hidden="true" />
      <span><b>이어받은 조건</b> {text}</span>
    </p>
  );
}

// 상세 설명(06 detail_answer): 요약 뒤에 둔다. figures 값과 글자가 같은 숫자만 강조
export function DetailText({ text, figures }) {
  if (!text) return null;
  return (
    <section className="qa-detail" aria-label="상세 설명">
      <h4>상세 설명</h4>
      {text.split(/\n+/).filter((l) => l.trim()).map((line, i) => (
        <p key={i}>{highlightParts(line, figures).map((p, j) => (p.hit ? <b key={j}>{p.text}</b> : <span key={j}>{p.text}</span>))}</p>
      ))}
    </section>
  );
}

// 되묻기: 되묻는 문장 + 선택지 버튼. 누르면 그 reply 문장을 다음 턴 질문으로 보낸다(onOption). 지난 되묻기는 버튼을 끈다
export function ClarifyBody({ card, onOption }) {
  return (
    <div className="qa-clarify">
      <p className="qa-answer__text"><MessageCircleQuestion size={20} aria-hidden="true" /> {card.clarification}</p>
      {card.options.length > 0 && (
        <div className="qa-clarify__opts" role="group" aria-label="선택지">
          {card.options.map((o) => (
            <button key={o.reply} type="button" className="v4-faq-chip" disabled={!onOption} onClick={() => onOption?.(o.reply)}>{o.label}</button>
          ))}
        </div>
      )}
      <p className="h-muted">{onOption ? "고르거나 아래 입력창에 직접 적어 주세요." : "이 되묻기에는 이미 답했어요."}</p>
    </div>
  );
}

// 대화 오류 카드의 다음 행동: 대화가 없거나 가득 참 → 새 대화로, 대화 기능을 못 씀 → 한 질문으로
export function ConvoActions({ card, onRetry }) {
  if (!onRetry || !card.convo) return null;
  const single = card.convo === "off";
  return (
    <button type="button" className="h-btn h-btn--plain" onClick={() => onRetry(card.question, single)}>
      <RotateCcw size={16} aria-hidden="true" /> {single ? "한 질문으로 묻기" : "새 대화로 다시 묻기"}
    </button>
  );
}
