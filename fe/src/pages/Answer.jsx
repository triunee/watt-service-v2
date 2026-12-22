import { ChevronRight, MessagesSquare, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";

import FollowUp from "../components/FollowUp.jsx";
import QuestionCard from "../components/QuestionCard.jsx";
import { carryFrom } from "../lib/answerParts.js";
import { breakLabel, followUps } from "../lib/conversation.js";
import { DATA_MAX, EMPTY_CONDITION } from "../lib/facilities.js";
import { useScopeSync } from "../lib/hooks.js";
import { isVerified } from "../lib/labels.js";

// 질문과 근거: 질문·답변 → 근거와 한계 · 결과 상세 → 이어서 질문하기. 오래된 질문이 위, 최신이 아래이며 이전 질문은 한 줄로 접는다.
// 카드는 화면 메모리에 있고, 서버에 저장된 답의 질의 ID 를 주소(?q=, 오래된 것부터 최근 10개)에 남긴다.
// 새로고침하거나 검증로그에서 ?q= 로 들어오면 메모리에 없는 ID 를 GET /queries/{id} 로 다시 읽는다.
// 질문 답은 채점 경로 코드가 제공 데이터 전체를 읽는다 → 기준을 늘 보인다.
// 이어 묻기는 대화 API로 보낸다: 앞 턴의 설비·기간·지표는 서버가 이어받고 해석 표시 줄로 알린다(조건 칩은 비워 둔다).
// 조건 칩을 직접 고르면 그 질문은 예전처럼 한 질문(scope)으로 보내고 대화는 끝난다(다음 이어 묻기는 새 대화).
// "새 대화"를 누르면 지금 대화 ID 를 비운다(다음 질문이 새 대화). 이어지지 않는 카드 사이에는 구분선을 긋는다.
// 지금 대화 ID 는 주소 ?c= 에 남기고, 새로고침하면 GET /conversations/{id} 로 턴을 되살린다(?q= 는 대화 밖 답만).
const KEEP_IN_URL = 10;

export default function Answer({ cards, convo, scope, onScope, onAsk, onScrap, onRestore, onResume, onNewConvo }) {
  const basis = useOutletContext();
  const { facilities } = useScopeSync(basis, scope, onScope);
  const ordered = useMemo(() => [...cards].reverse(), [cards]);
  const latest = ordered[ordered.length - 1];
  const [params, setParams] = useSearchParams();
  const urlIds = params.get("q") ?? "";
  const urlConvo = params.get("c") ?? "";
  const [restoring, setRestoring] = useState(null); // null | "loading" | "failed" | "gone"
  const requested = useRef(new Set()); // 한 번 읽으려 한 ID 는 다시 부르지 않는다
  const firstConvo = useRef(urlConvo); // 처음 열 때 주소에 있던 대화만 되살린다(화면 안에서 바뀐 대화는 App 메모리에 있음)
  const resuming = useRef(false); // 대화를 읽는 동안은 주소의 ?c= 를 지우지 않는다

  useEffect(() => {
    const id = firstConvo.current;
    firstConvo.current = "";
    if (!id || id === convo || cards.some((c) => c.conversationId === id)) return;
    resuming.current = true;
    setRestoring("loading");
    onResume(id).then((r) => { resuming.current = false; setRestoring(r === "ok" ? null : r); });
  }, [convo, cards, onResume]);

  // 주소에 있는데 메모리에 없는 답을 서버에서 다시 읽는다
  useEffect(() => {
    const missing = urlIds.split(",").filter((id) => id && !requested.current.has(id) && !cards.some((c) => c.queryId === id));
    if (!missing.length) return;
    missing.forEach((id) => requested.current.add(id));
    setRestoring("loading");
    onRestore(missing).then((n) => setRestoring(n < missing.length ? "failed" : null));
  }, [urlIds, cards, onRestore]);

  // 서버에 저장된 답만 주소에 남긴다(화면 오류·시간 초과처럼 저장 안 된 카드는 다시 읽을 수 없음). 지금 대화의 턴은 ?c= 로 되살리므로 뺀다
  const storedIds = ordered.filter((c) => c.stored && c.queryId && (!convo || c.conversationId !== convo))
    .map((c) => c.queryId).slice(-KEEP_IN_URL).join(",");
  useEffect(() => {
    if (firstConvo.current || resuming.current) return; // 주소의 대화를 아직 읽기 전·읽는 중
    const next = { ...(storedIds ? { q: storedIds } : {}), ...(convo ? { c: convo } : {}) };
    if ((next.q ?? "") !== urlIds || (next.c ?? "") !== urlConvo) setParams(next, { replace: true });
  }, [storedIds, convo, urlIds, urlConvo, setParams, restoring]);
  const [opened, setOpened] = useState([]); // 다시 펼친 이전 질문
  const [text, setText] = useState("");
  const input = useRef(null);
  const latestRef = useRef(null);
  const dataUntil = cards.find((c) => c.dataScope?.data_until)?.dataScope.data_until ?? DATA_MAX;

  // 직전 답의 수치 기간은 고를 수 있는 후보로만 보인다(고르면 조건 칩 → 한 질문). 조건 칩은 미리 채우지 않는다
  const done = [...ordered].reverse().find((c) => c.status === "done" && isVerified(c.answer));
  const carry = useMemo(() => carryFrom(done?.answer?.figures ?? []), [done?.answer]);
  const [cond, setCond] = useState(EMPTY_CONDITION);
  const follow = { scope: null, follow: true };
  // 대화 턴이 처리 중이면 이어 묻기·선택지를 막는다(같은 대화에 두 턴을 보내면 be 가 409 turn_in_progress)
  const waiting = cards.some((c) => c.kind === "answer" && c.status === "pending");

  // 새 질문 카드가 생기거나 그 답이 오면 카드 맨 위로 맞춘다. 답이 올 때도 맞추지 않으면 브라우저가 아래 입력창 위치를 지키느라
  // (scroll anchoring) 길어진 답이 화면 위로 밀려나 근거·그래프만 보인다
  useEffect(() => { latestRef.current?.scrollIntoView({ block: "start" }); }, [ordered.length, latest?.status]);

  async function submit() {
    const question = text.trim();
    const has = cond.units.length > 0 || cond.period !== null;
    setText("");
    const result = await onAsk(question, has ? { scope: { facilityIds: cond.units, start: cond.period?.start ?? null, end: cond.period?.end ?? null } } : follow);
    if (has) setCond(EMPTY_CONDITION);
    if (result?.state === "failed") setText((t) => t || question); // 실패하면 이전 답과 입력을 그대로 둔다
  }

  function startNew() {
    onNewConvo();
    setCond(EMPTY_CONDITION);
    input.current?.focus();
  }

  function reask(card) {
    setText(card.question);
    const s = card.scope;
    setCond({ units: s?.facilityIds ?? [], period: s?.start && s?.end ? { start: s.start, end: s.end } : null });
    input.current?.focus();
    input.current?.scrollIntoView({ block: "center" });
  }

  return (
    <div className="w-page w-page--narrow qa-page">
      <header className="qa-head">
        <p className="qa-crumb"><Link to="/">질문하기</Link><ChevronRight size={14} aria-hidden="true" /><span>질문과 근거</span></p>
        <div className="qa-head__row">
          <h1><MessagesSquare size={28} aria-hidden="true" /> 질문과 근거</h1>
          {convo && <button type="button" className="h-btn h-btn--plain" onClick={startNew}><Plus size={16} aria-hidden="true" /> 새 대화</button>}
        </div>
      </header>

      {restoring === "loading" && <p className="h-muted" role="status">이전 답을 불러오는 중이에요…</p>}
      {restoring === "failed" && <p className="h-muted" role="alert">이전 답 일부를 불러오지 못했어요. 검증로그에서 기록을 확인해 주세요.</p>}
      {restoring === "gone" && <p className="h-muted" role="alert">이전 대화를 찾을 수 없어요. 아래에서 질문하면 새 대화로 시작해요.</p>}
      {ordered.length === 0 && restoring !== "loading" && (
        <section className="qa-card"><p className="w-empty">아직 질문이 없어요. 아래에서 질문하거나 <Link to="/" className="h-link">홈</Link>의 자주 하는 질문으로 시작해 보세요.</p></section>
      )}
      {ordered.map((card, i) => (
        <div key={card.id} ref={card === latest ? latestRef : undefined} className="qa-item">
          <BreakLine text={breakLabel(ordered[i - 1], card)} />
          <QuestionCard card={card} collapsed={card !== latest && !opened.includes(card.id)}
            onExpand={() => setOpened((ids) => [...ids, card.id])} onScrap={onScrap} onReask={reask} onAlternative={(alt) => onAsk(alt, follow)}
            onOption={card === latest && card.conversationId === convo && !waiting ? (reply) => onAsk(reply, follow) : undefined}
            onRetry={(q, single) => onAsk(q, single ? { scope: null, single: true } : { scope: null })} />
        </div>
      ))}

      <FollowUp ref={input} first={ordered.length === 0} fresh={!convo} waiting={waiting} facilities={facilities} cond={cond} onCond={setCond}
        candidates={carry.periods} publicUntil={basis.publicUntil} dataUntil={dataUntil}
        suggestions={waiting ? [] : followUps(latest, convo)} onSuggest={(q) => onAsk(q, follow)}
        text={text} onText={setText} onSubmit={submit} onNewConvo={convo ? startNew : undefined} />
    </div>
  );
}

function BreakLine({ text }) {
  return text ? <p className="qa-break"><span>{text}</span></p> : null;
}
