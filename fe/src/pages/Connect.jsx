import { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";

import Connecting from "../components/Connecting.jsx";
import { useAuth } from "../lib/auth.js";

const MIN_SHOW_MS = 2500; // 로그인이 이미 끝난 채로 들어와도 화면이 번쩍이지 않게 보여 주는 시간(시연 때와 같은 값)

// QR 체험처럼 세션 쿠키를 받은 채 들어오는 첫 화면(/connecting). 로그인 확인이 끝나면 홈으로, 로그인 전이면 로그인 화면으로 보낸다.
// 로그인 자체는 서버가 한다. 계정 정보는 화면 코드에 두지 않는다.
export default function Connect() {
  const { status } = useAuth();
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setShown(true), MIN_SHOW_MS);
    return () => clearTimeout(t);
  }, []);
  if (status === "out") return <Navigate to="/login" replace />;
  if (status === "in" && shown) return <Navigate to="/" replace />;
  return <Connecting />;
}
