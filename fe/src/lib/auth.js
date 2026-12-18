// 로그인 상태. 쿠키(watt_session)는 httpOnly라 화면이 읽지 않고 /api/me 로만 확인한다.
import { createContext, useContext } from "react";

// status: checking | in | out · expired: 다른 API 가 401 을 줘서 나간 경우(LOGIN STATE C)
export const AuthContext = createContext({ status: "checking", expired: false, login: async () => {}, logout: async () => {} });

export const useAuth = () => useContext(AuthContext);

// /login?next= 로 받은 값은 같은 사이트 경로만 쓴다.
// 브라우저는 주소의 \ 를 / 로 바꾸고 탭·줄바꿈은 지운다. 그래서 "/\host"·"/<탭>/host"도 "//host"(외부 주소)가 된다.
export function safeNext(next) {
  if (!next || /[\\\t\r\n]/.test(next)) return "/";
  return next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/login") ? next : "/";
}
