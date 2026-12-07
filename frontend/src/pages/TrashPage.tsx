import { useCallback, useEffect, useState } from "react";
import { api, ApiError, TrashEvent } from "../api";
import { fmtDateTime } from "../cards/labels";
import { navigate } from "../router";

/** 설정 > 휴지통: 모든 카드의 삭제된 이벤트. 관리자가 복구할 수 있다. */
export function TrashPage() {
  const [items, setItems] = useState<TrashEvent[]>([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => api<TrashEvent[]>("GET", "/api/trash/events").then(setItems), []);
  useEffect(() => {
    load().catch(() => setError("휴지통을 불러오지 못했습니다."));
  }, [load]);

  const restore = async (ev: TrashEvent) => {
    setMsg("");
    setError("");
    try {
      await api("POST", `/api/events/${ev.id}/restore`);
      setMsg(`'${ev.title}' 이벤트를 ${ev.card_name} 카드에 복구했습니다.`);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "복구하지 못했습니다.");
    }
  };

  return (
    <section>
      <h2>설정 · 휴지통</h2>
      <p className="muted small">카드 타임라인에서 삭제한 이벤트입니다. 복구하면 원래 카드의 타임라인으로 돌아갑니다.</p>
      {msg && <p className="notice" role="status">{msg}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <table className="table">
        <thead>
          <tr><th>카드</th><th>이벤트 날짜</th><th>제목</th><th>내용</th><th>삭제자</th><th>삭제 일시</th><th></th></tr>
        </thead>
        <tbody>
          {items.map((ev) => (
            <tr key={ev.id}>
              <td><a href={`/cards/${ev.card_id}`} onClick={(e) => { e.preventDefault(); navigate(`/cards/${ev.card_id}`); }}>{ev.card_name}</a></td>
              <td>{ev.occurred_on}</td>
              <td>{ev.title}</td>
              <td className="wrap">{ev.content ?? ""}</td>
              <td>{ev.deleted_by ?? ""}</td>
              <td>{fmtDateTime(ev.deleted_at)}</td>
              <td><button className="link" onClick={() => restore(ev)}>복구</button></td>
            </tr>
          ))}
          {items.length === 0 && <tr><td colSpan={7} className="muted empty">휴지통이 비어 있습니다.</td></tr>}
        </tbody>
      </table>
    </section>
  );
}
