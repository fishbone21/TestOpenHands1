import { KeyboardEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, CardEvent } from "../api";
import { fmtDateTime, todayStr } from "./labels";

/**
 * 이벤트 타임라인(최신이 위). 상단 한 줄 입력창에서 Enter로 바로 저장한다.
 * 수정 시 이전 내용은 이력으로 남고, 삭제하면 '삭제된 이벤트'(휴지통)로 가서 복구할 수 있다.
 * 시스템 이벤트(상태 변경 등)는 수정·삭제할 수 없다.
 */
export function Timeline({ cardId, reloadKey }: { cardId: number; reloadKey: number }) {
  const [events, setEvents] = useState<CardEvent[]>([]);
  const [deleted, setDeleted] = useState<CardEvent[]>([]);
  const [showDeleted, setShowDeleted] = useState(false);
  const [date, setDate] = useState(todayStr());
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [editing, setEditing] = useState<{ id: number; occurred_on: string; title: string; content: string } | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const [a, d] = await Promise.all([
      api<CardEvent[]>("GET", `/api/cards/${cardId}/events`),
      api<CardEvent[]>("GET", `/api/cards/${cardId}/events?deleted=true`),
    ]);
    setEvents(a);
    setDeleted(d);
  }, [cardId]);
  useEffect(() => {
    load().catch(() => setError("타임라인을 불러오지 못했습니다."));
  }, [load, reloadKey]);

  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했습니다.");
    }
  };

  const add = () => {
    if (!title.trim() || !date) return;
    run(async () => {
      await api("POST", `/api/cards/${cardId}/events`, { occurred_on: date, title, content: content || null });
      setTitle("");
      setContent("");
    });
  };
  const onEnter = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && !e.nativeEvent.isComposing) {
      e.preventDefault();
      add();
    }
  };

  const saveEdit = () =>
    editing &&
    run(async () => {
      await api("PATCH", `/api/events/${editing.id}`, { occurred_on: editing.occurred_on, title: editing.title, content: editing.content || null });
      setEditing(null);
    });

  return (
    <div className="timeline">
      <div className="row-item quick-add" aria-label="이벤트 추가">
        <input type="date" aria-label="이벤트 날짜" value={date} onChange={(e) => setDate(e.target.value)} onKeyDown={onEnter} />
        <input aria-label="이벤트 제목" placeholder="제목 (Enter로 저장)" value={title} onChange={(e) => setTitle(e.target.value)} onKeyDown={onEnter} />
        <input aria-label="이벤트 내용" className="grow" placeholder="내용(이슈/메모)" value={content} onChange={(e) => setContent(e.target.value)} onKeyDown={onEnter} />
      </div>
      {error && <p className="error" role="alert">{error}</p>}

      <ol className="events">
        {events.map((ev) =>
          editing?.id === ev.id ? (
            <li key={ev.id} className="event editing">
              <div className="row-item">
                <input type="date" aria-label="수정 날짜" value={editing.occurred_on} onChange={(e) => setEditing({ ...editing, occurred_on: e.target.value })} />
                <input aria-label="수정 제목" value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} />
                <input aria-label="수정 내용" className="grow" value={editing.content} onChange={(e) => setEditing({ ...editing, content: e.target.value })} />
                <button type="button" onClick={saveEdit}>저장</button>
                <button type="button" className="secondary" onClick={() => setEditing(null)}>취소</button>
              </div>
            </li>
          ) : (
            <li key={ev.id} className={`event ${ev.kind}`}>
              <div className="event-head">
                <span className="event-date">{ev.occurred_on}</span>
                <strong>{ev.title}</strong>
                {ev.kind === "system" && <span className="tag">시스템</span>}
                <span className="muted small">{ev.created_by ?? ""} · {fmtDateTime(ev.created_at)}{ev.updated_at && " · 수정됨"}</span>
                {ev.kind === "user" && (
                  <span className="actions">
                    <button className="link small" onClick={() => setEditing({ id: ev.id, occurred_on: ev.occurred_on, title: ev.title, content: ev.content ?? "" })}>수정</button>
                    <button className="link small" onClick={() => run(() => api("DELETE", `/api/events/${ev.id}`))}>삭제</button>
                  </span>
                )}
              </div>
              {ev.content && <div className="event-body">{ev.content}</div>}
              {ev.revisions.length > 0 && (
                <details className="small muted">
                  <summary>수정 이력 {ev.revisions.length}건</summary>
                  <ul>
                    {ev.revisions.map((r, i) => (
                      <li key={i}>{fmtDateTime(r.edited_at)} {r.edited_by ?? ""} 수정 전: [{r.occurred_on}] {r.title}{r.content ? ` — ${r.content}` : ""}</li>
                    ))}
                  </ul>
                </details>
              )}
            </li>
          ),
        )}
        {events.length === 0 && <li className="muted">기록이 없습니다.</li>}
      </ol>

      <div className="deleted-events">
        <button className="link small" onClick={() => setShowDeleted(!showDeleted)}>
          삭제된 이벤트 {deleted.length}건 {showDeleted ? "숨기기" : "보기"}
        </button>
        {showDeleted && (
          <ul>
            {deleted.map((ev) => (
              <li key={ev.id} className="dim">
                [{ev.occurred_on}] {ev.title}
                <span className="muted small"> · 삭제: {ev.deleted_by ?? ""} {fmtDateTime(ev.deleted_at)}</span>
                <button className="link small" onClick={() => run(() => api("POST", `/api/events/${ev.id}/restore`))}>복구</button>
              </li>
            ))}
            {deleted.length === 0 && <li className="muted small">삭제된 이벤트가 없습니다.</li>}
          </ul>
        )}
      </div>
    </div>
  );
}
