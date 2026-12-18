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

/** 파일 업로드(multipart). fields는 함께 보낼 폼 값 */
export async function upload<T = unknown>(path: string, file: File, fields: Record<string, string>): Promise<T> {
  await ensureCsrf();
  const fd = new FormData();
  fd.append("file", file);
  Object.entries(fields).forEach(([k, v]) => fd.append(k, v));
  const res = await fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": csrfToken() },
    body: fd,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && onUnauthorized) onUnauthorized();
    if (res.status === 413) throw new ApiError(413, "파일이 너무 큽니다.");
    throw new ApiError(res.status, typeof data.detail === "string" ? data.detail : "파일을 올리지 못했습니다.");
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
  role: "admin";
  totp_enabled: boolean;
  last_login_at: string | null;
}

export interface UserRow {
  id: number;
  name: string;
  email: string;
  role: "admin" | "user"; // "user"는 v0.1에서 남은 비활성 계정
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

// ---------------- 인사카드(v0.2 내부 직원) ----------------

export type CardStatus = "employed" | "left";
export type EmploymentType = "regular" | "contract" | "other";
export type DocType = "resume" | "cover_letter" | "portfolio" | "interview" | "other";

export interface Department {
  id: number;
  name: string;
  active: boolean;
  sort: number;
  card_count: number;
}

export interface CardListItem {
  id: number;
  name: string;
  employee_no: string | null;
  status: CardStatus;
  department: string;
  position: string;
  hired_on: string | null;
  latest_grade: string | null;
  latest_grade_year: number | null;
  salary: number | null;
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
  graduated_ym: string | null;
}

export interface Career {
  company: string;
  position: string | null;
  start_ym: string | null;
  end_ym: string | null;
}

export interface CardInput {
  name: string;
  employee_no: string | null;
  email: string | null;
  phone: string | null;
  gender: "남" | "여" | null;
  employment_type: EmploymentType;
  memo: string | null;
  educations: Education[];
  careers: Career[];
}

export interface CardCreateInput extends CardInput {
  hired_on: string;
  department: string;
  position: string;
}

export interface Employment {
  id: number;
  hired_on: string;
  left_on: string | null;
  exit_reason: string | null;
  exit_memo: string | null;
}

export interface Card extends CardInput {
  id: number;
  status: CardStatus;
  allowed_transitions: CardStatus[];
  department: string;
  position: string;
  employments: Employment[];
  assignments: { effective_on: string; department: string; position: string; changed_by: string | null; changed_at: string }[];
  deletable: boolean;
  delete_blocked_reason: string | null;
  created_at: string;
  updated_at: string;
  status_changed_at: string;
}

export interface CardFile {
  id: number;
  category: "onboarding" | "attachment" | string;
  doc_type: DocType | null;
  employment_id: number | null;
  original_name: string;
  content_type: string;
  size: number;
  previewable: boolean;
  uploaded_by: string | null;
  uploaded_at: string;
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

// ---------------- 연도별 평가(B단계) ----------------

export type Grade = "A" | "B" | "C" | "D";

export interface EvalFile extends CardFile {
  kind: "eval_self" | "eval_leader";
  superseded_at: string | null;
  superseded_by: string | null;
}

export interface Evaluation {
  year: number;
  status: "in_progress" | "confirmed";
  leader_name: string | null;
  grade: Grade | null;
  comment: string | null;
  confirmed_on: string | null;
  confirmed_by: string | null;
  updated_by: string | null;
  updated_at: string;
  files: EvalFile[];
  previous_files: EvalFile[];
  revisions: { grade: Grade; comment: string; edited_by: string | null; edited_at: string }[];
  compensation: { raise_rate: number | null; bonus_total: number | null; salary_change_count?: number } | null;
}

export interface Evaluations {
  years: number[];
  items: Evaluation[];
}

// ---------------- 연봉·보너스(C단계) ----------------

export type SalaryType = "initial" | "regular" | "promotion" | "special" | "decrease" | "other";
export type BonusType = "performance" | "holiday" | "special" | "other";

export interface SalaryInput {
  effective_on: string;
  change_type: SalaryType;
  before: number | null;
  after: number;
  eval_year: number | null;
  memo: string | null;
}

export interface Salary extends SalaryInput {
  id: number;
  raise_rate: number | null;
  eval_grade: Grade | null;
  guideline_rate: number | null;
  guideline_year: number | null;
  guideline_amount: number | null;
  diff_pp: number | null;
  scheduled: boolean;
  created_by: string | null;
  created_at: string;
  updated_by: string | null;
  updated_at: string | null;
  deleted_at: string | null;
  revisions: (SalaryInput & { edited_by: string | null; edited_at: string })[];
}

export interface BonusInput {
  paid_on: string;
  kind: BonusType;
  amount: number;
  eval_year: number | null;
  memo: string | null;
}

export interface Bonus extends BonusInput {
  id: number;
  eval_grade: Grade | null;
  created_by: string | null;
  created_at: string;
  updated_by: string | null;
  updated_at: string | null;
  deleted_at: string | null;
  revisions: (BonusInput & { edited_by: string | null; edited_at: string })[];
}

export interface Compensation {
  current_salary: number | null;
  current_since: string | null;
  scheduled: Salary | null;
  salary_changes: Salary[];
  bonuses: Bonus[];
  bonus_by_year: { year: number; total: number; year_end_salary: number | null; ratio: number | null }[];
  deleted_salary_changes: Salary[];
  deleted_bonuses: Bonus[];
}

export interface RaiseGuide {
  eval_year: number;
  apply_year: number;
  grade: Grade | null;
  rate: number | null;
  table_year: number | null;
}

export interface Guidelines {
  years: { year: number; rates: Record<Grade, number | null> }[];
  revisions: { year: number; grade: Grade; old_rate: number | null; new_rate: number | null; edited_by: string | null; edited_at: string }[];
}

export interface TrashCompItem {
  kind: "salary" | "bonus";
  id: number;
  card_id: number;
  card_name: string;
  date: string;
  label: string;
  deleted_at: string;
  deleted_by: string | null;
}

// ---------------- 상담·히스토리(D단계) ----------------

export type CounselKind = "year_end" | "special";
export type SpecialType = "grievance" | "performance" | "compensation" | "transfer" | "resignation" | "discipline" | "personal" | "other";

export interface CounselInput {
  kind: CounselKind;
  held_on: string;
  year: number | null;
  special_type: SpecialType | null;
  title: string | null;
  counselors: string;
  content: string;
  opinion: string | null;
  follow_up: string | null;
}

export interface CounselSummary {
  id: number;
  kind: CounselKind;
  year: number;
  held_on: string;
  special_type: SpecialType | null;
  title: string | null;
  counselors: string;
  file_count: number;
  created_by: string | null;
  created_at: string;
  updated_at: string | null;
  deleted_at: string | null;
}

export interface YearContext {
  year: number;
  grade: Grade | null;
  evaluation_status: "in_progress" | "confirmed" | null;
  salary_changes: { effective_on: string; change_type: SalaryType; before: number | null; after: number; raise_rate: number | null }[];
  bonuses: { paid_on: string; kind: BonusType; amount: number }[];
  bonus_total: number | null;
}

export interface CounselDetail extends CounselSummary {
  content: string;
  opinion: string | null;
  follow_up: string | null;
  updated_by: string | null;
  files: CardFile[];
  revisions: (Omit<CounselInput, "kind"> & { edited_by: string | null; edited_at: string })[];
  context: YearContext | null;
  notice: string;
}

export interface CounselList {
  notice: string;
  year_end: CounselSummary[];
  special: CounselSummary[];
  deleted: CounselSummary[];
}

export interface TrashCounselItem {
  id: number;
  card_id: number;
  card_name: string;
  kind: CounselKind;
  held_on: string;
  label: string;
  deleted_at: string;
  deleted_by: string | null;
}

export type HistoryCategory = "evaluation" | "compensation" | "counsel" | "move" | "other";

export interface HistoryItem {
  key: string;
  source: "event" | "salary" | "bonus" | "counsel";
  source_id: number;
  category: HistoryCategory;
  date: string;
  title: string;
  detail: string | null;
  system: boolean;
  event: CardEvent | null;
}

export interface HistoryOut {
  items: HistoryItem[];
  years: number[];
  categories: Record<HistoryCategory, string>;
}

export interface YearSummary {
  year: number;
  grade: Grade | null;
  year_end_salary: number | null;
  raise_rate: number | null;
  guideline_rate: number | null;
  diff_pp: number | null;
  bonus_total: number | null;
  year_end_counsel: string | null;
  special_counsel_count: number;
}

// ---------------- 운영 보안(E단계) ----------------

export interface AuditRow {
  id: number;
  at: string;
  user_id: number | null;
  user_name: string | null;
  user_email: string | null;
  category: string;
  action: string;
  label: string;
  card_id: number | null;
  target: string | null;
  ip: string | null;
  flags: string | null;
}

export interface AuditPage {
  items: AuditRow[];
  total: number;
  page: number;
  page_size: number;
  categories: Record<string, string>;
  retention_years: number;
}

export interface AccessRow {
  id: number;
  at: string;
  user_name: string | null;
  user_email: string | null;
  ip: string | null;
  action: string;
  result: string;
  failure: boolean;
  new_ip: boolean;
  disallowed: boolean;
  highlight: boolean;
}

export interface SystemSettings {
  smtp_host: string;
  smtp_port: number;
  smtp_user: string;
  smtp_password_set: boolean;
  smtp_from: string;
  smtp_starttls: boolean;
  smtp_ssl: boolean;
  login_warning: string;
  footer_notice: string;
  ip_allowlist_enabled: boolean;
  ip_allowlist: string[];
  retention_years_after_leave: number;
  audit_retention_years: number;
  current_ip: string | null;
  current_ip_allowed: boolean;
}

export type SystemSettingsInput = Omit<SystemSettings, "smtp_password_set" | "current_ip" | "current_ip_allowed"> & {
  smtp_password: string | null;
};

export interface Disposal {
  retention_years: number;
  targets: { card_id: number; name: string; employee_no: string | null; department: string; left_on: string | null; due_on: string; overdue_days: number }[];
  logs: { id: number; card_id: number; reason: string; actor: string | null; disposed_at: string }[];
}
