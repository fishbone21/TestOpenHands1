import { CardStatus, Folder } from "../api";

export const STATUS_LABEL: Record<CardStatus, string> = {
  applying: "지원중",
  on_hold: "보류",
  rejected: "불합격",
  employed: "재직",
  left: "퇴사",
};
export const STATUS_ORDER: CardStatus[] = ["applying", "on_hold", "rejected", "employed", "left"];

export const EXIT_REASON_LABEL: Record<string, string> = {
  voluntary: "자발",
  recommended: "권고",
  contract_end: "계약만료",
  other: "기타",
};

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
export function ymRange(start: string | null, end: string | null, current = false): string {
  const e = current ? "현재" : end || "?";
  if (!start && !end && !current) return "";
  return `${start || "?"} ~ ${e}`;
}

/** 폴더 목록을 트리 순서(상위 → 하위)로 펼친다. 선택 상자용 이름 포함 */
export function folderOptions(folders: Folder[]): { id: number; label: string; depth: number; folder: Folder }[] {
  const tops = folders.filter((f) => f.parent_id === null).sort((a, b) => a.name.localeCompare(b.name, "ko"));
  const out: { id: number; label: string; depth: number; folder: Folder }[] = [];
  for (const t of tops) {
    out.push({ id: t.id, label: t.name, depth: 0, folder: t });
    folders
      .filter((c) => c.parent_id === t.id)
      .sort((a, b) => a.name.localeCompare(b.name, "ko"))
      .forEach((c) => out.push({ id: c.id, label: `${t.name} > ${c.name}`, depth: 1, folder: c }));
  }
  return out;
}

/** 상태 전환에 필요한 입력값이 모두 채워졌는지(서버도 같은 규칙으로 검사한다) */
export function missingForTransition(
  to: CardStatus,
  v: { hired_on?: string; department?: string; position?: string; left_on?: string; exit_reason?: string; hold_reason?: string; hold_review_on?: string },
): string[] {
  const blank = (s?: string) => !s || !s.trim();
  const need: [string, boolean][] =
    to === "employed"
      ? [["입사일", blank(v.hired_on)], ["부서", blank(v.department)], ["보직", blank(v.position)]]
      : to === "left"
        ? [["퇴사일", blank(v.left_on)], ["퇴사 사유", blank(v.exit_reason)]]
        : to === "on_hold"
          ? [["보류 사유", blank(v.hold_reason)], ["재검토일", blank(v.hold_review_on)]]
          : [];
  return need.filter(([, miss]) => miss).map(([label]) => label);
}
