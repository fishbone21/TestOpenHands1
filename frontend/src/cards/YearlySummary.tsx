import { useEffect, useState } from "react";
import { api, YearSummary } from "../api";
import { diffPp, pct, won } from "./labels";

/** 연도별 요약표(spec 7장): 입사 연도부터 올해까지 한 줄씩. 기록이 없는 칸은 비워 둔다. */
export function YearlySummary({ cardId, reloadKey, amounts = false }: { cardId: number; reloadKey: number; amounts?: boolean }) {
  const [rows, setRows] = useState<YearSummary[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<YearSummary[]>("GET", `/api/cards/${cardId}/yearly-summary${amounts ? "?amounts=true" : ""}`)
      .then((r) => setRows([...r].sort((a, b) => b.year - a.year)))
      .catch(() => setError("연도별 요약을 불러오지 못했습니다."));
  }, [cardId, reloadKey, amounts]);
  if (error) return <p className="error">{error}</p>;
  if (!rows) return <p className="muted">불러오는 중…</p>;
  const blank = (s: string | null | undefined) => (s && s !== "-" ? s : "");
  return (
    <table className="table compact yearly-summary">
      <thead>
        <tr>
          <th>연도</th><th>최종 등급</th><th className="num">연봉(연말 기준)</th><th className="num">인상률</th>
          <th className="num">권장 인상률</th><th className="num">보너스 합계</th><th>연말 상담</th><th className="num">특별 상담 수</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.year}>
            <td>{r.year}</td>
            <td>{r.grade ? <span className={`grade g-${r.grade}`}>{r.grade}</span> : ""}</td>
            <td className="num">{amounts ? (r.year_end_salary !== null ? won(r.year_end_salary) : "") : <span className="muted">숨김</span>}</td>
            <td className="num">
              {blank(pct(r.raise_rate))}
              {r.diff_pp !== null && <div className="muted small">{diffPp(r.diff_pp)}</div>}
            </td>
            <td className="num">{blank(pct(r.guideline_rate))}</td>
            <td className="num">{amounts ? (r.bonus_total !== null ? won(r.bonus_total) : "") : <span className="muted">숨김</span>}</td>
            <td>{r.year_end_counsel ?? ""}</td>
            <td className="num">{r.special_counsel_count || ""}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
