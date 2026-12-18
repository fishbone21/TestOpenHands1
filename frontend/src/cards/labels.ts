import { CardStatus, DocType, EmploymentType } from "../api";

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
