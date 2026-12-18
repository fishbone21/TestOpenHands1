import { KeyboardEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, CardEvent, CounselDetail, HistoryCategory, HistoryItem, HistoryOut } from "../api";
import { YearContextBox } from "./CounselsPanel";
import { fmtDateTime, HISTORY_CATEGORY_LABEL, HISTORY_ICON, todayStr } from "./labels";

/**
 * 통합 히스토리(spec 7장): 상태·부서 변경, 평가 확정, 연봉·보너스, 상담, 일반 이벤트를 날짜 최신순으로.
 * 종류·연도 필터, 상단 한 줄 입력창(Enter로 일반 이벤트 저장), 누르면 상세를 펼친다.
 * 시스템 기록은 수정·삭제할 수 없고, 일반 이벤트는 수정 이력과 휴지통 복구를 지원한다.
 */
export function HistoryPanel({ cardId, reloadKey, amounts = false, onChanged }: {
  cardId: number;
  reloadKey: number;
  /** "연봉·보너스 보기"를 켰을 때만 금액을 함께 불러온다 */
  amounts?: boolean;
  onChanged?: () => void;
}) {
  const [data, setData] = useState<HistoryOut | null>(null);
  const [category, setCategory] = useState<HistoryCategory | "">("");
  const [year, setYear] = useState<number | "">("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [counsel, setCounsel] = useState<CounselDetail | null>(null);
  const [deleted, setDeleted] = useState<CardEvent[]>([]);
  const [showDeleted, setShowDeleted] = useState(false);
  const [date, setDate] = useState(todayStr());
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [editing, setEditing] = useState<{ id: number; occurred_on: string; title: string; content: string } | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const q = new URLSearchParams();
    if (category) q.set("category", category);
    if (year) q.set("year", String(year));
    if (amounts) q.set("amounts", "true");
    const qs = q.toString();
    const [h, d] = await Promise.all([
      api<HistoryOut>("GET", `/api/cards/${cardId}/history${qs ? `?${qs}` : ""}`),
      api<CardEvent[]>("GET", `/api/cards/${cardId}/events?deleted=true`),
    ]);
    setData(h);
    setDeleted(d);
  }, [cardId, category, year, amounts]);
  useEffect(() => {
    load().catch(() => setError("히스토리를 불러오지 못했습니다."));
  }, [load, reloadKey]);

  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    try {
      await fn();
      await load();
      onChanged?.();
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

  const toggle = async (it: HistoryItem) => {
    if (expanded === it.key) return setExpanded(null);
    setExpanded(it.key);
    setCounsel(null);
    if (it.source === "counsel") {
      try {
        setCounsel(await api<CounselDetail>("GET", `/api/counsels/${it.source_id}`));
      } catch (e) {
        setError(e instanceof ApiError ? e.message : "상담 내용을 열지 못했습니다.");
      }
    }
  };

  const items = data?.items ?? [];

  return (
    <div className="timeline">
      <div className="row-item quick-add" aria-label="이벤트 추가">
        <input type="date" aria-label="이벤트 날짜" value={date} onChange={(e) => setDate(e.target.value)} onKeyDown={onEnter} />
        <input aria-label="이벤트 제목" placeholder="제목 (Enter로 저장)" value={title} onChange={(e) => setTitle(e.target.value)} onKeyDown={onEnter} />
        <input aria-label="이벤트 내용" className="grow" placeholder="내용(이슈/메모)" value={content} onChange={(e) => setContent(e.target.value)} onKeyDown={onEnter} />
      </div>

      <div className="row-item filters" role="group" aria-label="히스토리 필터">
        <button className={category === "" ? "chip on" : "chip"} onClick={() => setCategory("")}>전체</button>
        {(Object.keys(HISTORY_CATEGORY_LABEL) as HistoryCategory[]).map((c) => (
          <button key={c} className={category === c ? "chip on" : "chip"} aria-pressed={category === c} onClick={() => setCategory(c)}>
            {HISTORY_CATEGORY_LABEL[c]}
          </button>
        ))}
        <select aria-label="연도 필터" value={year} onChange={(e) => setYear(e.target.value ? Number(e.target.value) : "")}>
          <option value="">전체 연도</option>
          {(data?.years ?? []).map((y) => <option key={y} value={y}>{y}</option>)}
        </select>
      </div>
      {error && <p className="error" role="alert">{error}</p>}

      <ol className="events">
        {items.map((it) => {
          const ev = it.event;
          if (ev && editing?.id === ev.id)
            return (
              <li key={it.key} className="event editing">
                <div className="row-item">
                  <input type="date" aria-label="수정 날짜" value={editing.occurred_on} onChange={(e) => setEditing({ ...editing, occurred_on: e.target.value })} />
                  <input aria-label="수정 제목" value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} />
                  <input aria-label="수정 내용" className="grow" value={editing.content} onChange={(e) => setEditing({ ...editing, content: e.target.value })} />
                  <button type="button" onClick={saveEdit}>저장</button>
                  <button type="button" className="secondary" onClick={() => setEditing(null)}>취소</button>
                </div>
              </li>
            );
          const open = expanded === it.key;
          const expandable = it.source === "counsel" || !!it.detail || (ev?.revisions.length ?? 0) > 0;
          return (
            <li key={it.key} className={`event cat-${it.category} ${it.system ? "system" : ""}`}>
              <div className="event-head">
                <span className={`cat-icon cat-${it.category}`} title={HISTORY_CATEGORY_LABEL[it.category]} aria-label={HISTORY_CATEGORY_LABEL[it.category]}>
                  {HISTORY_ICON[it.category]}
                </span>
                <span className="event-date">{it.date}</span>
                {expandable ? (
                  <button className="link event-title" aria-expanded={open} onClick={() => toggle(it)}><strong>{it.title}</strong></button>
                ) : (
                  <strong>{it.title}</strong>
                )}
                {it.system && <span className="tag">시스템</span>}
                {ev && (
                  <span className="muted small">{ev.created_by ?? ""} · {fmtDateTime(ev.created_at)}{ev.updated_at && " · 수정됨"}</span>
                )}
                {ev && ev.kind === "user" && (
                  <span className="actions">
                    <button className="link small" onClick={() => setEditing({ id: ev.id, occurred_on: ev.occurred_on, title: ev.title, content: ev.content ?? "" })}>수정</button>
                    <button className="link small" onClick={() => run(() => api("DELETE", `/api/events/${ev.id}`))}>삭제</button>
                  </span>
                )}
              </div>
              {open && it.source !== "counsel" && it.detail && <div className="event-body">{it.detail}</div>}
              {open && it.source === "counsel" && (
                counsel?.id === it.source_id ? (
                  <div className="event-body">
                    {counsel.context && <YearContextBox ctx={counsel.context} />}
                    <div className="pre">{counsel.content}</div>
                    {counsel.opinion && <div className="pre"><span className="muted">직원 의견·요청:</span> {counsel.opinion}</div>}
                    {counsel.follow_up && <div className="pre"><span className="muted">후속 조치:</span> {counsel.follow_up}</div>}
                    {counsel.files.length > 0 && <div className="muted small">첨부 {counsel.files.length}건(상담 기록 영역에서 열람)</div>}
                  </div>
                ) : (
                  <div className="muted small">불러오는 중…</div>
                )
              )}
              {open && ev && ev.revisions.length > 0 && (
                <ul className="small muted">
                  {ev.revisions.map((r, i) => (
                    <li key={i}>{fmtDateTime(r.edited_at)} {r.edited_by ?? ""} 수정 전: [{r.occurred_on}] {r.title}{r.content ? ` — ${r.content}` : ""}</li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
        {data && items.length === 0 && <li className="muted">기록이 없습니다.</li>}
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
