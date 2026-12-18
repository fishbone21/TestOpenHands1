import { useCallback, useEffect, useState } from "react";
import { api, ApiError, TrashCompItem, TrashCounselItem, TrashEvent } from "../api";
import { fmtDateTime } from "../cards/labels";
import { navigate } from "../router";

interface Row {
  key: string;
  kind: string;
  card_id: number;
  card_name: string;
  date: string;
  title: string;
  detail: string;
  deleted_by: string | null;
  deleted_at: string;
  restore: string; // 복구 API 경로
}

/** 휴지통 출처: 히스토리 이벤트, 연봉·보너스, 상담 */
export const TRASH_SOURCES: { path: string; toRows: (items: never[]) => Row[] }[] = [
  {
    path: "/api/trash/events",
    toRows: (items: TrashEvent[]) =>
      items.map((ev) => ({
        key: `e${ev.id}`, kind: "히스토리", card_id: ev.card_id, card_name: ev.card_name, date: ev.occurred_on,
        title: ev.title, detail: ev.content ?? "", deleted_by: ev.deleted_by, deleted_at: ev.deleted_at ?? "",
        restore: `/api/events/${ev.id}/restore`,
      })),
  },
  {
    path: "/api/trash/compensation",
    toRows: (items: TrashCompItem[]) =>
      items.map((it) => ({
        key: `${it.kind}${it.id}`, kind: it.kind === "salary" ? "연봉" : "보너스", card_id: it.card_id, card_name: it.card_name,
        date: it.date, title: it.label, detail: "", deleted_by: it.deleted_by, deleted_at: it.deleted_at,
        restore: it.kind === "salary" ? `/api/salary-changes/${it.id}/restore` : `/api/bonuses/${it.id}/restore`,
      })),
  },
  {
    path: "/api/trash/counsels",
    toRows: (items: TrashCounselItem[]) =>
      items.map((it) => ({
        key: `c${it.id}`, kind: "상담", card_id: it.card_id, card_name: it.card_name, date: it.held_on,
        title: it.label, detail: "", deleted_by: it.deleted_by, deleted_at: it.deleted_at,
        restore: `/api/counsels/${it.id}/restore`,
      })),
  },
];

/** 설정 > 휴지통: 삭제한 히스토리·연봉·보너스·상담 기록. 관리자가 복구할 수 있다. */
export function TrashPage() {
  const [rows, setRows] = useState<Row[]>([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    const all = await Promise.all(TRASH_SOURCES.map((s) => api<never[]>("GET", s.path).then(s.toRows)));
    setRows(all.flat().sort((a, b) => (a.deleted_at < b.deleted_at ? 1 : -1)));
  }, []);
  useEffect(() => {
    load().catch(() => setError("휴지통을 불러오지 못했습니다."));
  }, [load]);

  const restore = async (r: Row) => {
    setMsg("");
    setError("");
    try {
      await api("POST", r.restore);
      setMsg(`'${r.title}' 기록을 ${r.card_name} 카드에 복구했습니다.`);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "복구하지 못했습니다.");
    }
  };

  return (
    <section>
      <h2>설정 · 휴지통</h2>
      <p className="muted small">삭제한 기록입니다. 복구하면 원래 카드로 돌아갑니다. 금액과 상담 내용은 여기에서 보이지 않습니다.</p>
      {msg && <p className="notice" role="status">{msg}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <table className="table">
        <thead>
          <tr><th>종류</th><th>카드</th><th>날짜</th><th>제목</th><th>내용</th><th>삭제자</th><th>삭제 일시</th><th></th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <td><span className="tag">{r.kind}</span></td>
              <td><a href={`/cards/${r.card_id}`} onClick={(e) => { e.preventDefault(); navigate(`/cards/${r.card_id}`); }}>{r.card_name}</a></td>
              <td>{r.date}</td>
              <td>{r.title}</td>
              <td className="wrap">{r.detail}</td>
              <td>{r.deleted_by ?? ""}</td>
              <td>{fmtDateTime(r.deleted_at)}</td>
              <td><button className="link" onClick={() => restore(r)}>복구</button></td>
            </tr>
          ))}
          {rows.length === 0 && <tr><td colSpan={8} className="muted empty">휴지통이 비어 있습니다.</td></tr>}
        </tbody>
      </table>
    </section>
  );
}
