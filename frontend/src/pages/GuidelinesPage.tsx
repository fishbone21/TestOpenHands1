import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, Grade, Guidelines } from "../api";
import { fmtDateTime } from "../cards/labels";

const GRADES: Grade[] = ["A", "B", "C", "D"];
type Draft = Record<Grade, string>;
const blank: Draft = { A: "", B: "", C: "", D: "" };

/** 설정 > 등급별 권장 인상률(인상 적용 연도별). 연봉 입력과 요약표에 참고로만 보인다. */
export function GuidelinesPage() {
  const [data, setData] = useState<Guidelines | null>(null);
  const [year, setYear] = useState(new Date().getFullYear());
  const [draft, setDraft] = useState<Draft>(blank);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => api<Guidelines>("GET", "/api/raise-guidelines").then(setData), []);
  useEffect(() => {
    load().catch(() => setError("권장 인상률을 불러오지 못했습니다."));
  }, [load]);
  // 고른 연도의 저장된 값으로 입력란을 채운다
  useEffect(() => {
    const row = data?.years.find((y) => y.year === year);
    setDraft(row ? (Object.fromEntries(GRADES.map((g) => [g, row.rates[g] === null ? "" : String(row.rates[g])])) as Draft) : blank);
  }, [data, year]);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setMsg("");
    setError("");
    const rates = Object.fromEntries(GRADES.map((g) => [g, draft[g].trim() === "" ? null : Number(draft[g])]));
    if (Object.values(rates).some((v) => v !== null && Number.isNaN(v))) return setError("숫자로 입력하세요.");
    try {
      setData(await api<Guidelines>("PUT", `/api/raise-guidelines/${year}`, { rates }));
      setMsg(`${year}년 평가 기준 권장 인상률을 저장했습니다.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "저장하지 못했습니다.");
    }
  };

  return (
    <section>
      <h2>설정 · 등급별 권장 인상률</h2>
      <p className="muted small">
        인상이 적용되는 연도별로 정합니다. 예: 2025년 평가로 2026년 1월에 인상하면 2026년 표를 씁니다. 연봉 기록에 연결한 평가의 확정 등급으로 권장 인상률과 참고 금액을 보여 주며, 금액을 자동으로 채우지 않습니다.
        표가 없는 연도는 그 이전 가장 최근 연도의 표를 씁니다.
      </p>
      <form className="inline-form" onSubmit={save} aria-label="권장 인상률 입력">
        <label className="inline">적용 연도<input type="number" aria-label="적용 연도" value={year} min={1900} max={3000} onChange={(e) => setYear(Number(e.target.value))} className="rate-input" /></label>
        {GRADES.map((g) => (
          <label key={g} className="inline">{g}
            <input aria-label={`${g} 권장 인상률`} className="rate-input" inputMode="decimal" value={draft[g]} onChange={(e) => setDraft({ ...draft, [g]: e.target.value })} />%
          </label>
        ))}
        <button>저장</button>
      </form>
      {msg && <p className="notice" role="status">{msg}</p>}
      {error && <p className="error" role="alert">{error}</p>}

      <table className="table narrow-table">
        <thead><tr><th>적용 연도</th>{GRADES.map((g) => <th key={g}>{g}</th>)}</tr></thead>
        <tbody>
          {data?.years.map((y) => (
            <tr key={y.year} className={y.year === year ? "sel" : ""}>
              <td><button className="link" onClick={() => setYear(y.year)}>{y.year}</button></td>
              {GRADES.map((g) => <td key={g} className="num">{y.rates[g] === null ? "-" : `${y.rates[g]}%`}</td>)}
            </tr>
          ))}
          {data && data.years.length === 0 && <tr><td colSpan={5} className="muted">아직 정한 표가 없습니다.</td></tr>}
        </tbody>
      </table>

      {data && data.revisions.length > 0 && (
        <details className="small">
          <summary>변경 이력 {data.revisions.length}건</summary>
          <ul>
            {data.revisions.map((r, i) => (
              <li key={i}>{fmtDateTime(r.edited_at)} {r.edited_by ?? ""} · {r.year} {r.grade}: {r.old_rate === null ? "없음" : `${r.old_rate}%`} → {r.new_rate === null ? "없음" : `${r.new_rate}%`}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
