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

// ---------------- 인사카드(2단계) ----------------

export type CardStatus = "applying" | "on_hold" | "rejected" | "employed" | "left";

export interface Folder {
  id: number;
  name: string;
  parent_id: number | null;
  card_count: number;
}

export interface FolderTree {
  folders: Folder[];
  total: number;
  unfiled: number;
}

export interface CardListItem {
  id: number;
  name: string;
  status: CardStatus;
  folder_id: number | null;
  folder: string | null;
  school: string | null;
  recent_company: string | null;
  date: string | null;
  date_kind: "applied" | "hired";
}

export interface CardList {
  items: CardListItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface Education {
  school: string;
  major: string | null;
  gpa: string | null;
  gpa_max: string | null;
  start_ym: string | null;
  graduated_ym: string | null;
}

export interface Activity {
  kind: "activity" | "training";
  name: string;
  start_ym: string | null;
  end_ym: string | null;
  description: string | null;
}

export interface Career {
  company: string;
  position: string | null;
  start_ym: string | null;
  end_ym: string | null;
  is_current: boolean;
  is_parttime: boolean;
  duties: string | null;
}

export interface Project {
  name: string;
  summary: string | null;
}

export interface CardInput {
  name: string;
  email: string | null;
  phone: string | null;
  apply_channel: string | null;
  applied_on: string | null;
  folder_id: number | null;
  gender: "남" | "여" | null;
  github_url: string | null;
  gap_override: string | null;
  educations: Education[];
  activities: Activity[];
  careers: Career[];
  projects: Project[];
}

export interface Card extends CardInput {
  id: number;
  status: CardStatus;
  allowed_transitions: CardStatus[];
  folder: string | null;
  hold_reason: string | null;
  hold_review_on: string | null;
  department: string | null;
  position: string | null;
  gap: {
    gaps: { start_ym: string; end_ym: string; months: number }[];
    unclear: string[];
    reference_ym: string;
    override: string | null;
  };
  employments: { id: number; hired_on: string; left_on: string | null; exit_reason: string | null; exit_memo: string | null }[];
  assignments: { department: string; position: string; changed_by: string | null; changed_at: string }[];
  created_at: string;
  updated_at: string;
  status_changed_at: string;
}

export interface CardEvent {
  id: number;
  card_id: number;
  kind: "user" | "system";
  occurred_on: string;
  title: string;
  content: string | null;
  data: Record<string, unknown> | null;
  created_by: string | null;
  created_at: string;
  updated_at: string | null;
  deleted_at: string | null;
  deleted_by: string | null;
  revisions: { occurred_on: string; title: string; content: string | null; edited_by: string | null; edited_at: string }[];
}

export interface TrashEvent extends CardEvent {
  card_name: string;
}

export interface Evaluations {
  editable: boolean;
  years: number[];
  items: {
    year: number;
    grade: "A" | "B" | "C" | "D";
    comment: string;
    updated_by: string | null;
    updated_at: string;
    revisions: { grade: string; comment: string; edited_by: string | null; edited_at: string }[];
  }[];
}
