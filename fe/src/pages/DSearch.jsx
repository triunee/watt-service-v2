import { ArrowLeft } from "lucide-react";
import { useOutletContext } from "react-router-dom";

import QuestionForm from "../components/QuestionForm.jsx";
import { useScopeSync } from "../lib/hooks.js";

// QUESTIONS d_search(홈의 "상세 검색"): 설비·기간을 골라 질문한다. 운영보고서는 운영보고서 메뉴(/reports)에서 만든다.
// 설비·기간은 홈과 같이 자료 기준에 맞춘다(설비는 /api/facilities, 기간 상한은 공개 상한).
export default function DSearch({ scope, onScope, onBack, onAsk }) {
  const basis = useOutletContext();
  const { facilities } = useScopeSync(basis, scope, onScope);
  return (
    <div className="w-page w-page--narrow">
      <div><button type="button" className="h-link ds-back" onClick={onBack}><ArrowLeft size={14} aria-hidden="true" /> 돌아가기</button></div>
      <header className="w-head">
        <h1>상세 검색</h1>
        <p>설비와 기간을 고르고 질문하세요. 고른 조건은 이 질문에만 쓰고 대화로 이어지지 않아요.</p>
      </header>
      <QuestionForm scope={scope} onScope={onScope} onSubmit={onAsk} list={facilities} max={basis.publicUntil} />
    </div>
  );
}
