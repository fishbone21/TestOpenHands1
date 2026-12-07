import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, Evaluations } from "../api";
import { fmtDateTime } from "./labels";

/** 연도별 평가(관리자 전용). 연도 목록은 서버가 입사 연도~올해로 계산해 준다(코드에 고정하지 않음). */
export function EvaluationsPanel({ cardId, reloadKey }: { cardId: number; reloadKey: number }) {
  const [data, setData] = useState<Evaluations | null>(null);
  const [year, setYear] = useState<number | "">("");
  const [grade, setGrade] = useState("");
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => api<Evaluations>("GET", `/api/cards/${cardId}/evaluations`).then(setData), [cardId]);
  useEffect(() => {
    load().catch(() => setError("평가를 불러오지 못했습니다."));
  }, [load, reloadKey]);

  if (!data || (!data.editable && data.items.length === 0)) return null;

  const pick = (y: number | "") => {
    setYear(y);
    const ex = data.items.find((i) => i.year === y);
    setGrade(ex?.grade ?? "");
    setComment(ex?.comment ?? "");
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      setData(await api<Evaluations>("PUT", `/api/cards/${cardId}/evaluations/${year}`, { grade, comment }));
      setYear("");
      setGrade("");
      setComment("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "저장하지 못했습니다.");
    }
  };

  return (
    <div className="evaluations">
      {data.editable && (
        <form className="row-item" onSubmit={submit} aria-label="평가 입력">
          <select aria-label="평가 연도" value={year} onChange={(e) => pick(e.target.value ? Number(e.target.value) : "")}>
            <option value="">연도 선택</option>
            {data.years.map((y) => <option key={y} value={y}>{y}년</option>)}
          </select>
          <select aria-label="등급" value={grade} onChange={(e) => setGrade(e.target.value)}>
            <option value="">등급</option>
            {["A", "B", "C", "D"].map((g) => <option key={g} value={g}>{g}</option>)}
          </select>
          <input aria-label="평가 코멘트" className="grow" placeholder="코멘트(필수)" value={comment} onChange={(e) => setComment(e.target.value)} />
          <button disabled={!year || !grade || !comment.trim()}>저장</button>
        </form>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <table className="table">
        <thead><tr><th>연도</th><th>등급</th><th>코멘트</th><th>입력</th></tr></thead>
        <tbody>
          {data.items.map((it) => (
            <tr key={it.year}>
              <td>{it.year}</td>
              <td>{it.grade}</td>
              <td className="wrap">
                {it.comment}
                {it.revisions.length > 0 && (
                  <details className="small muted">
                    <summary>수정 이력 {it.revisions.length}건</summary>
                    <ul>{it.revisions.map((r, i) => <li key={i}>{fmtDateTime(r.edited_at)} 수정 전: {r.grade} — {r.comment}</li>)}</ul>
                  </details>
                )}
              </td>
              <td className="muted small">{it.updated_by ?? ""} {fmtDateTime(it.updated_at)}</td>
            </tr>
          ))}
          {data.items.length === 0 && <tr><td colSpan={4} className="muted">입력된 평가가 없습니다.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
