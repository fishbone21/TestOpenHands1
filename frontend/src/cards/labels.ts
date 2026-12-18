import { BonusType, CardStatus, DocType, EmploymentType, HistoryCategory, SalaryType, SpecialType } from "../api";

export const STATUS_LABEL: Record<CardStatus, string> = {
  employed: "재직",
  left: "퇴사",
};
export const STATUS_ORDER: CardStatus[] = ["employed", "left"];

export const EXIT_REASON_LABEL: Record<string, string> = {
  voluntary: "자발",
  recommended: "권고",
  contract_end: "계약만료",
  other: "기타",
};

export const EMPLOYMENT_TYPE_LABEL: Record<EmploymentType, string> = {
  regular: "정규직",
  contract: "계약직",
  other: "기타",
};

export const DOC_TYPE_LABEL: Record<DocType, string> = {
  resume: "이력서",
  cover_letter: "자기소개서",
  portfolio: "포트폴리오",
  interview: "면접평가",
  other: "기타",
};

/** 업로드 가능한 형식(서버도 같은 규칙으로 검사한다) */
export const FILE_ACCEPT = ".pdf,.docx,.xlsx,.hwp,.hwpx,.jpg,.jpeg,.png";
export const FILE_ACCEPT_LABEL = "PDF, DOCX, XLSX, HWP·HWPX, JPG·PNG · 파일당 20MB";

/** 오늘 날짜(브라우저 기준) "YYYY-MM-DD" */
export function todayStr(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function fmtDateTime(d: string | null): string {
  return d ? new Date(d).toLocaleString("ko-KR", { dateStyle: "short", timeStyle: "short" }) : "-";
}

/** 연월 구간 표시: 2019-03 ~ 2021-02 */
export function ymRange(start: string | null, end: string | null): string {
  if (!start && !end) return "";
  return `${start || "?"} ~ ${end || "?"}`;
}

export function fmtSize(bytes: number): string {
  if (bytes < 1024) return `${bytes}B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)}KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)}MB`;
}

/** 상태 전환에 필요한 입력값이 모두 채워졌는지(서버도 같은 규칙으로 검사한다) */
export function missingForTransition(
  to: CardStatus,
  v: { hired_on?: string; department?: string; position?: string; left_on?: string; exit_reason?: string },
): string[] {
  const blank = (s?: string) => !s || !s.trim();
  const need: [string, boolean][] =
    to === "employed"
      ? [["재입사일", blank(v.hired_on)], ["부서", blank(v.department)], ["보직", blank(v.position)]]
      : [["퇴사일", blank(v.left_on)], ["퇴사 사유", blank(v.exit_reason)]];
  return need.filter(([, miss]) => miss).map(([label]) => label);
}

export const SALARY_TYPE_LABEL: Record<SalaryType, string> = {
  initial: "입사 시 최초 연봉",
  regular: "정기 인상",
  promotion: "승진",
  special: "특별 조정",
  decrease: "감액",
  other: "기타",
};

export const BONUS_TYPE_LABEL: Record<BonusType, string> = {
  performance: "성과급",
  holiday: "명절",
  special: "특별",
  other: "기타",
};

/** 원 단위 금액: 54000000 → "54,000,000원" */
export function won(n: number | null | undefined): string {
  return n === null || n === undefined ? "-" : `${n.toLocaleString("ko-KR")}원`;
}

/** 인상률 표시: 8 → "+8.00%", -10 → "-10.00%" */
export function pct(n: number | null | undefined): string {
  if (n === null || n === undefined) return "-";
  return `${n > 0 ? "+" : ""}${n.toFixed(2)}%`;
}

/** 권장 대비: 1 → "권장 대비 +1.00%p" */
export function diffPp(n: number | null | undefined): string {
  if (n === null || n === undefined) return "";
  return `권장 대비 ${n > 0 ? "+" : ""}${n.toFixed(2)}%p`;
}

/** 화면 계산용 인상률(서버와 같은 규칙: 소수 둘째 자리 반올림) */
export function raiseRate(before: number | null, after: number | null): number | null {
  if (!before || after === null) return null;
  return Math.round(((after - before) / before) * 100 * 100) / 100;
}

export const SPECIAL_TYPE_LABEL: Record<SpecialType, string> = {
  grievance: "고충",
  performance: "성과",
  compensation: "보상",
  transfer: "이동",
  resignation: "퇴사 의사",
  discipline: "징계",
  personal: "개인 사정",
  other: "기타",
};

export const HISTORY_CATEGORY_LABEL: Record<HistoryCategory, string> = {
  evaluation: "평가",
  compensation: "보상",
  counsel: "상담",
  move: "인사 이동",
  other: "기타",
};

/** 히스토리 종류 아이콘(글자 표시) */
export const HISTORY_ICON: Record<HistoryCategory, string> = {
  evaluation: "평",
  compensation: "₩",
  counsel: "상",
  move: "인",
  other: "•",
};

export const SENSITIVE_NOTICE = "상담 내용은 업무상 필요한 사실만 기록하고, 건강·가족 등 민감 정보는 최소한으로 적으십시오.";
