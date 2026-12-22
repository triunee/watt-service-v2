import { useMemo, useState } from "react";

import PeriodPicker from "./PeriodPicker.jsx";
import { DATA_MIN, FACILITY_NAMES, PRESETS, fillPreset } from "../lib/facilities.js";

// 상세 검색: 설비 선택 · 조회 기간 · 자주 확인하는 내용 · 질문 입력 (d_search)
// 설비 목록은 /api/facilities(list = useLoad 결과, 리플레이면 시계 기준으로 잘림), 이름은 FE 정의.
// 목록을 못 받으면 FE 고정 목록을 실자료처럼 보이지 않고 오류와 다시 시도만 보인다. max = 공개 상한.
// 기간은 PeriodPicker 가 자료 범위 안에서만 고르게 하고, 범위 밖 처음 값은 useScopeSync 가 최근 완료월로 맞춘다.
export default function QuestionForm({ scope, onScope, onSubmit, list, max }) {
  const [text, setText] = useState("");
  const [preset, setPreset] = useState("");
  const ids = useMemo(() => (list.data ?? []).map((f) => f.id), [list.data]);
  const picked = scope.facilityIds.length;
  const allOn = ids.length > 0 && picked === ids.length;
  const canAsk = text.trim() && picked > 0;

  function toggle(id) {
    const next = scope.facilityIds.includes(id) ? scope.facilityIds.filter((x) => x !== id) : [...scope.facilityIds, id];
    onScope({ ...scope, facilityIds: ids.filter((x) => next.includes(x)) });
  }

  function pickPreset(value) {
    setPreset(value);
    if (value) setText(fillPreset(value, scope, ids)); // 직접 입력을 다시 고르면 질문은 그대로 둔다
  }

  function clear() {
    setText("");
    setPreset("");
  }

  function submit(event) {
    event.preventDefault();
    if (canAsk) onSubmit(text.trim());
  }

  return (
    <form className="w-card" onSubmit={submit}>
      <div className="ds-units" role="group" aria-label="설비 선택">
        <div className="ds-units__head">
          <span className="ds-label">설비 <small>{allOn ? `전체 ${ids.length}기` : `${picked}기 선택`}</small></span>
          <button type="button" className="h-link" disabled={ids.length === 0}
            onClick={() => onScope({ ...scope, facilityIds: allOn ? [] : ids })}>
            {allOn ? "전체 해제" : "전체 선택"}
          </button>
        </div>
        {list.status === "loading" && <p className="h-muted">설비 목록을 불러오는 중이에요.</p>}
        {list.status === "error" && (
          <p className="h-muted" role="alert">
            설비 목록을 불러오지 못했어요. <button type="button" className="h-link" onClick={list.reload}>다시 시도</button>
          </p>
        )}
        <div className="ds-units__grid">
          {ids.map((id) => (
            <label key={id} className="ds-unit">
              <input type="checkbox" checked={scope.facilityIds.includes(id)} onChange={() => toggle(id)} />
              <span><strong>{id}</strong><small>{FACILITY_NAMES[id] ?? ""}</small></span>
            </label>
          ))}
        </div>
        {ids.length > 0 && picked === 0 && <p className="h-muted" role="alert">설비를 1기 이상 선택해 주세요.</p>}
      </div>

      <div className="ds-row">
        <div className="ds-field">
          <span className="ds-label">조회 기간</span>
          <PeriodPicker key={max} value={{ start: scope.start, end: scope.end }} min={DATA_MIN} max={max} onApply={(p) => onScope({ ...scope, ...p })} />
        </div>
        <label className="ds-field">
          <span className="ds-label">자주 확인하는 내용</span>
          <select className="w-select" value={preset} onChange={(e) => pickPreset(e.target.value)}>
            <option value="">직접 입력</option>
            {PRESETS.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </label>
      </div>

      <label className="ds-field">
        <span className="ds-label">질문</span>
        <textarea className="h-input h-textarea" rows={3} value={text} onChange={(e) => setText(e.target.value)} maxLength={4096}
          placeholder="예: 발전량 합계와 설비별 순위는?" />
      </label>

      <div className="w-actions">
        <button type="button" className="h-btn h-btn--secondary" disabled={!text} onClick={clear}>지우기</button>
        <button type="submit" className="h-btn h-btn--primary" disabled={!canAsk}>질문하기</button>
      </div>
    </form>
  );
}
