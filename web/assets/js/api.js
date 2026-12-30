// Tiny fetch wrapper around the LINGUA 精听工坊 API (Bearer token + cookie session).
const API_BASE = window.LINGUA_API_BASE || "";
export const TOKEN_KEY = "lingua_token";

export function getToken() {
  try { return localStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; }
}
export function setToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch (e) { /* noop */ }
}

// Append the session token to a private media URL so <audio>/<video>/<img> elements can load it
// even when the browser does not send the HttpOnly session cookie (iOS ITP, in-app WebViews).
// The backend accepts ?access_token= for /media/** (see _ProtectedMediaStaticFiles).
export function withMediaToken(rawUrl, token = getToken()) {
  const url = String(rawUrl || "");
  if (!url || !token) return url;
  if (!url.startsWith("/media/") && !url.startsWith("/api/")) return url;
  if (/[?&]access_token=/.test(url)) return url;
  return url + (url.includes("?") ? "&" : "?") + "access_token=" + encodeURIComponent(token);
}

export class ApiError extends Error {
  constructor(message, status = 0, body = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

function messageFromBody(body, status) {
  if (!body) return `请求失败（${status}）`;
  if (typeof body === "string") {
    try { body = JSON.parse(body); } catch {
      if (/^\s*<!doctype html|<html[\s>]/i.test(body)) {
        return `服务暂时不可用（网关错误 ${status}），请稍后重试`;
      }
      return body.slice(0, 180) || `请求失败（${status}）`;
    }
  }
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail) && body.detail.length) {
    const first = body.detail[0];
    return first.msg ? `${(first.loc || []).slice(-1)[0] || ""} ${first.msg}`.trim() : "请求参数不正确";
  }
  if (body.error && typeof body.error.message === "string") return body.error.message;
  if (typeof body.message === "string") return body.message;
  return `请求失败（${status}）`;
}

export async function api(path, { method = "GET", body, formData, signal, timeout = 60000, auth = true } = {}) {
  const opts = { method, headers: {}, credentials: "same-origin" };
  if (formData) {
    opts.body = formData;
  } else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  if (auth) {
    const token = getToken();
    if (token) opts.headers["Authorization"] = `Bearer ${token}`;
  }
  const controller = timeout ? new AbortController() : null;
  let timer = null;
  if (controller) {
    if (signal) signal.addEventListener("abort", () => controller.abort(), { once: true });
    timer = setTimeout(() => controller.abort(), timeout);
    opts.signal = controller.signal;
  }
  let resp;
  try {
    resp = await fetch(`${API_BASE}/api/v1${path}`, opts);
  } catch (err) {
    if (timer) clearTimeout(timer);
    if (err.name === "AbortError") throw new ApiError("请求超时，请稍后重试", 0);
    throw new ApiError("无法连接后端服务，请确认服务已启动", 0);
  }
  if (timer) clearTimeout(timer);
  const contentType = resp.headers.get("content-type") || "";
  let parsed = null;
  if (contentType.includes("application/json")) {
    try { parsed = await resp.json(); } catch { parsed = null; }
  } else {
    const text = await resp.text();
    try { parsed = JSON.parse(text); } catch { parsed = text; }
  }
  if (!resp.ok) {
    if (resp.status === 401 && auth && !path.startsWith("/auth/login") && !path.startsWith("/auth/register")) {
      setToken("");
      try { window.dispatchEvent(new CustomEvent("lingua:unauthorized")); } catch (e) { /* noop */ }
    }
    throw new ApiError(messageFromBody(parsed, resp.status), resp.status, parsed);
  }
  return parsed;
}

export const get = (path, opts) => api(path, { ...opts, method: "GET" });
export const post = (path, body, opts) => api(path, { ...opts, method: "POST", body });
export const patch = (path, body, opts) => api(path, { ...opts, method: "PATCH", body });
export const put = (path, body, opts) => api(path, { ...opts, method: "PUT", body });
export const del = (path, opts) => api(path, { ...opts, method: "DELETE" });
