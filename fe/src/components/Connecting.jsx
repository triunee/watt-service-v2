import { useEffect, useState } from "react";

import logo from "../assets/watt-logo.png";

// 계정 연결 대기 화면: 로고(빛 스윕) → 상태 문구 → 진행 막대. 팀 저장소 PR #192 connecting.html 을 컴포넌트로 옮긴 것.
// 밑 문구는 2.2초마다 바뀌고, 10초가 넘으면 오래 걸린다는 안내로 멈춘다.
const STEPS = ["계정을 확인하고 있습니다", "발전소 데이터를 불러오고 있습니다", "첫 화면을 구성하고 있습니다"];
const SLOW_TEXT = "연결이 평소보다 오래 걸리고 있습니다. 잠시만 기다려 주세요";
const STEP_MS = 2200;
const SLOW_MS = 10_000;

function useStepText() {
  const [tick, setTick] = useState(0);
  const slow = tick * STEP_MS > SLOW_MS;
  useEffect(() => {
    if (slow) return undefined;
    const t = setInterval(() => setTick((n) => n + 1), STEP_MS);
    return () => clearInterval(t);
  }, [slow]);
  return slow ? SLOW_TEXT : STEPS[tick % STEPS.length];
}

// late: 금방 끝나는 확인에서는 깜빡이지 않게 0.4초 뒤에 나타난다(m-connecting.css)
export default function Connecting({ late = false }) {
  const text = useStepText();
  return (
    <main className={`m-conn${late ? " m-conn--late" : ""}`} aria-busy="true" style={{ "--m-conn-logo": `url("${logo}")` }}>
      <svg className="m-conn__waves" viewBox="0 0 800 120" preserveAspectRatio="none" aria-hidden="true">
        <path className="is-a" d="M0 70 Q50 30 100 70 T200 70 T300 70 T400 70 T500 70 T600 70 T700 70 T800 70" />
        <path className="is-b" d="M0 85 Q50 55 100 85 T200 85 T300 85 T400 85 T500 85 T600 85 T700 85 T800 85" />
      </svg>
      <div className="m-conn__brand"><div className="m-conn__logo" role="img" aria-label="WATT" /></div>
      <div className="m-conn__status" role="status">
        <p className="m-conn__msg">계정으로 연결 중<span className="m-conn__dots" aria-hidden="true"><i /><i /><i /></span></p>
        <div className="m-conn__bar" aria-hidden="true" />
        <p key={text} className="m-conn__sub">{text}</p>
      </div>
    </main>
  );
}
