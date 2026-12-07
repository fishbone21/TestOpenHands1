/** 백엔드 API 호출. CSRF 토큰 쿠키를 읽어 헤더로 보낸다. */
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)insacard_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

async function ensureCsrf() {
  if (!csrfToken()) await fetch("/api/public/config", { credentials: "same-origin" });
}

export async function api<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  if (method !== "GET") await ensureCsrf();
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: {
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...(method !== "GET" ? { "X-CSRF-Token": csrfToken() } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && onUnauthorized && !path.startsWith("/api/auth/login")) onUnauthorized();
    let msg = "요청을 처리하지 못했습니다.";
    if (typeof data.detail === "string") msg = data.detail;
    else if (Array.isArray(data.detail) && data.detail[0]?.msg) msg = String(data.detail[0].msg).replace(/^Value error, /, "");
    throw new ApiError(res.status, msg);
  }
  return data as T;
}

export interface PublicConfig {
  app_name: string;
  app_version: string;
  login_warning: string;
  footer_notice: string;
  session_idle_minutes: number;
}

export interface Me {
  id: number;
  name: string;
  email: string;
  role: "admin" | "user";
  totp_enabled: boolean;
  last_login_at: string | null;
}

export interface UserRow {
  id: number;
  name: string;
  email: string;
  role: "admin" | "user";
  status: "invited" | "active" | "disabled";
  totp_enabled: boolean;
  locked: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface MailResult {
  user: UserRow;
  mail_sent: boolean;
  link: string | null;
}

export interface TotpSetup {
  secret: string;
  otpauth_uri: string;
  qr_svg: string;
}
