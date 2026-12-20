// 백엔드 호출. 엔드포인트·본문 형식은 contracts/api/openapi.json 을 따른다.

export class ApiError extends Error {
  constructor(status, code, message, detail = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

// 로그인 API 밖에서 401 이 오면 로그인 만료로 보고 알린다(lib/auth.jsx 가 받는다).
let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn;
}
export function notifyUnauthorized() {
  onUnauthorized();
}

// 상단바 빨강 점 판정(COM_01): 응답 없음·5xx 면 false, 그 밖의 응답이면 true 를 알린다.
let onReachable = () => {};
export function setReachableHandler(fn) {
  onReachable = fn;
}

// 서버 시각. 보관함·검증로그의 빠른 기간 선택은 "서버 오늘" 기준이라 응답의 Date 헤더로 맞춘다(초 단위).
let clockOffsetMs = 0;
function syncClock(header) {
  const t = header ? Date.parse(header) : NaN;
  if (!Number.isNaN(t)) clockOffsetMs = t - Date.now();
}
export const serverNow = () => new Date(Date.now() + clockOffsetMs);

// 응답 없음(네트워크 오류)은 status 0 으로 바꾼다.
export async function request(method, path, { body, signal, query } = {}) {
  const qs = query ? new URLSearchParams(Object.entries(query).flatMap(([k, v]) =>
    v == null || v === "" ? [] : Array.isArray(v) ? v.map((x) => [k, x]) : [[k, v]])).toString() : "";
  let response;
  try {
    response = await fetch(`/api${path}${qs ? `?${qs}` : ""}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (e) {
    onReachable(false);
    if (e?.name === "AbortError") throw e;
    throw new ApiError(0, "network_error", "응답 없음");
  }
  onReachable(response.status < 500);
  syncClock(response.headers.get("Date"));
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = { ...(data.detail ?? {}) };
    // 429 의 기다릴 초: 본문 retry_after_s 가 없으면 Retry-After 헤더(초)에서 채운다
    const retryAfter = Number(response.headers.get("Retry-After"));
    if (detail.retry_after_s == null && Number.isFinite(retryAfter) && retryAfter > 0) detail.retry_after_s = retryAfter;
    if (response.status === 401 && !path.startsWith("/auth/")) notifyUnauthorized();
    throw new ApiError(response.status, detail.error_code ?? "http_error", detail.message ?? response.statusText, detail);
  }
  return data;
}

// 질문(Q1). /api/queries 가 아직 없으면(404·405) /api/ask 로 보낸다(handoff B-14).
// scope 는 한 질문만: { facility_ids, period: { start, end } }. 메인은 설비만·기간만 보낼 수 있어서 기간이 없으면 period 를 뺀다
// (be QueryScope: facility_ids 비우면 전체 설비, period 는 선택). /api/ask 는 scope 를 무시한다.
export async function ask(question, queryId, scope, signal, references) {
  const period = scope?.start && scope?.end ? { period: { start: scope.start, end: scope.end } } : {};
  const body = {
    question,
    ...(queryId ? { query_id: queryId } : {}),
    ...(scope && !references?.length ? { scope: { facility_ids: scope.facilityIds, ...period } } : {}),
    ...(references?.length ? { references } : {}), // 최대 3건, scope 와 함께 보내면 422(be queries.py)
  };
  try {
    return await request("POST", "/queries", { signal, body }); // Q2 모양 { state, answer, blocked, error, ... }
  } catch (e) {
    if (!(e instanceof ApiError) || ![404, 405].includes(e.status)) throw e;
    return request("POST", "/ask", { signal, body }); // 06 답변 스키마
  }
}

// 기다리면 되는 거절(429 busy·rate_limited, 409 turn_in_progress)의 안내 문구. 아니면 null.
// 대화 턴과 한 질문(/queries·/ask)이 같이 쓴다. retry_after_s 가 없으면(busy 는 null) "잠시 뒤"로 적는다.
export function waitMessageOf(e) {
  if (!(e instanceof ApiError)) return null;
  const s = Number(e.detail?.retry_after_s) || null;
  const when = s ? `${s}초 뒤` : "잠시 뒤";
  if (e.code === "turn_in_progress") return "앞 질문의 답을 아직 만들고 있어요. 답이 나온 뒤에 다시 보내 주세요.";
  if (e.code === "rate_limited") return `질문을 너무 자주 보냈어요. ${when} 다시 질문해 주세요.`;
  if (e.code === "busy") return `지금 다른 질문의 답을 만들고 있어요. ${when} 다시 질문해 주세요.`;
  if (e.status === 429) return e.detail?.message || `질문이 몰려 있어요. ${when} 다시 질문해 주세요.`;
  return null;
}
