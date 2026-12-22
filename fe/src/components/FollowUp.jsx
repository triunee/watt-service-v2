import { ChevronUp, Search, SlidersHorizontal } from "lucide-react";
import { forwardRef, useCallback, useState } from "react";

import BottomSheet from "./BottomSheet.jsx";
import PeriodChip from "./PeriodChip.jsx";
import UnitSelect from "./UnitSelect.jsx";
import { DATA_MIN, EMPTY_CONDITION } from "../lib/facilities.js";
import { formatPeriod } from "../lib/labels.js";
import { useIsMobile } from "../lib/mobile.js";

// 이어서 질문하기: 질문과 근거 화면 아래에 늘 붙어 있는 입력줄. 조건 칩을 비워 두면 대화 API로 보내 앞 턴의 설비·기간·지표를 서버가 이어받는다.
// 조건 칩(설비·대상일)을 고르면 그 질문은 한 질문 API에 scope 로 보낸다(대화와 따로, 다음 질문부터 새 대화).
// waiting: 대화 턴 답을 기다리는 중. 조건 칩 없는 이어 묻기는 막는다(조건 칩을 고른 한 질문은 보낼 수 있음)
// candidates: 직전 답의 수치 기간이 여럿이면 기간 칩 안에 보이는 후보(어느 쪽이 "그날"인지 화면이 정하지 않는다)
// suggestions: 누르면 바로 보내는 이어 묻기 문구. fresh: 다음 질문이 새 대화로 시작함
const FollowUp = forwardRef(function FollowUp({ first = false, fresh = false, waiting = false, facilities, cond, onCond, candidates, publicUntil, dataUntil,
  suggestions = [], onSuggest, text, onText, onSubmit, onNewConvo }, inputRef) {
  const has = cond.units.length > 0 || cond.period !== null;
  const blocked = waiting && !has;
  const mobile = useIsMobile();
  const [sheet, setSheet] = useState(false);
  const closeSheet = useCallback(() => setSheet(false), []);

  function submit(event) {
    event.preventDefault();
    if (!text.trim()) { inputRef.current?.focus(); return; }
    if (blocked) return;
    send(onSubmit);
  }

  // 휴대폰: 보낸 뒤 키보드를 내려 답이 보이게 한다
  function send(run) {
    if (mobile) inputRef.current?.blur();
    run();
  }

  // 휴대폰: 입력 중에 줄 안의 버튼을 누르면 입력창 초점이 먼저 풀려 탭바가 다시 나오고, 버튼이 밀려 눌림이 사라진다 → 초점을 그대로 둔다
  function keepFocus(event) {
    if (mobile && event.currentTarget.contains(event.target) && !event.target.closest("input")) event.preventDefault();
  }

  const clear = has && <button type="button" className="v4-link-muted" onClick={() => onCond(EMPTY_CONDITION)}>조건 지우기</button>;
  const hint = has ? "이 조건으로 한 질문만 따로 물어요. 그다음 질문부터는 새 대화가 돼요."
    : fresh ? `${first ? "" : "새 대화로 시작해요. "}설비와 기간을 질문에 함께 적어 주세요.`
      : "앞 대화의 설비와 기간을 이어받아요. \"그날\"처럼 답 속 날짜를 가리킬 때는 날짜로 적어 주세요.";
  const condBlock = (
    <div className="v4-cond qa-cond" role="group" aria-label="조회 조건">
      <UnitSelect list={facilities} selected={cond.units} onChange={(units) => onCond({ ...cond, units })} />
      <PeriodChip value={cond.period} min={DATA_MIN} max={publicUntil} label="대상 기간" dayLabel="대상일" candidates={candidates.length > 1 ? candidates.slice(0, 4) : []}
        onChange={(period) => onCond({ ...cond, period })} />
      {!mobile && clear}
    </div>
  );
  const suggest = suggestions.length > 0 && !has && (
    <div className="qa-suggest" role="group" aria-label="이어서 물어볼 말">
      {suggestions.map((q) => <button key={q} type="button" className="v4-faq-chip" onClick={() => send(() => onSuggest(q))}>{q}</button>)}
    </div>
  );
  // 휴대폰 화면: 조건 칩(설비 여러 개 · 기간)을 입력창 위 한 줄 요약으로 접고, 누르면 시트에서 고친다
  const summary = has
    ? [cond.units.length ? `설비 ${cond.units.length}기` : null, cond.period ? formatPeriod(cond.period.start, cond.period.end) : null].filter(Boolean).join(" · ")
    : fresh ? "지정 안 함 · 새 대화" : "지정 안 함 · 앞 대화에 이어서";

  return (
    <section className={`qa-follow${mobile ? " m-follow" : ""}`} aria-label={first ? "질문하기" : "이어서 질문하기"} onMouseDown={keepFocus}>
      {mobile ? (
        <>
          {suggest}
          <div className="m-follow__cond">
            <button type="button" className={`m-follow__sum${has ? " is-on" : ""}`} aria-haspopup="dialog" onClick={() => setSheet(true)}>
              <SlidersHorizontal size={13} aria-hidden="true" />
              <span><b>조건</b> {summary}</span>
              <ChevronUp size={13} aria-hidden="true" />
            </button>
            {clear || (onNewConvo && <button type="button" className="v4-link-muted" onClick={onNewConvo}>새 대화</button>)}
          </div>
        </>
      ) : <div className="qa-follow__top">{condBlock}{suggest}</div>}
      <form className="v4-search qa-search" onSubmit={submit} role="search">
        <Search size={20} strokeWidth={2.5} className="v4-search__icon" aria-hidden="true" />
        <input ref={inputRef} className="v4-search__input" value={text} onChange={(e) => onText(e.target.value)} maxLength={4096}
          placeholder={fresh ? "궁금한 내용을 입력하세요" : "이어서 궁금한 내용을 입력하세요"} aria-label="질문 입력" />
        {text && <button type="button" className="v4-search__clear" aria-label="지우기" onClick={() => { onText(""); inputRef.current?.focus(); }}>×</button>}
        <button type="submit" className="v4-search__submit" disabled={blocked}>{blocked ? "답 기다리는 중" : "질문하기 →"}</button>
      </form>
      {mobile && sheet && (
        <BottomSheet title="조회 조건" onClose={closeSheet}
          footer={<button type="button" className="m-sheet__done" onClick={closeSheet}>적용</button>}>
          <div className="m-follow__sheet">{condBlock}<p className="h-muted">{hint}</p></div>
        </BottomSheet>
      )}
      <p className={`qa-follow__note${has ? " is-on" : ""}`}><span>{hint}</span><span>자료 ~{dataUntil}</span></p>
    </section>
  );
});

export default FollowUp;
