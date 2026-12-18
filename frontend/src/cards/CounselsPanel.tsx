import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, CounselDetail, CounselInput, CounselList, CounselSummary, SpecialType, upload, YearContext } from "../api";
import { DropZone, fileUrl } from "./FilesPanel";
import {
  BONUS_TYPE_LABEL,
  fmtDateTime,
  fmtSize,
  pct,
  SALARY_TYPE_LABEL,
  SENSITIVE_NOTICE,
  SPECIAL_TYPE_LABEL,
  todayStr,
  won,
} from "./labels";

type Editing = { kind: "year_end" | "special"; counsel: CounselDetail | null };

/**
 * 연말 상담·특별 상담(spec 6장). 목록에는 날짜·종류·상담자만 보이고,
 * 내용은 항목을 펼칠 때 상세 조회로 불러온다(상세 열람은 감사 로그에 남는다).
 */
export function CounselsPanel({ cardId, years, reloadKey, onChanged }: {
  cardId: number;
  years: number[];
  reloadKey: number;
  onChanged?: () => void;
}) {
  const [list, setList] = useState<CounselList | null>(null);
  const [open, setOpen] = useState<CounselDetail | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [showDeleted, setShowDeleted] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => api<CounselList>("GET", `/api/cards/${cardId}/counsels`).then(setList), [cardId]);
  useEffect(() => {
    load().catch(() => setError("상담 기록을 불러오지 못했습니다."));
  }, [load, reloadKey]);

  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    try {
      await fn();
      await load();
      onChanged?.();
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했습니다.");
      return false;
    }
  };

  const toggle = async (c: CounselSummary) => {
    if (open?.id === c.id) return setOpen(null);
    setError("");
    try {
      setOpen(await api<CounselDetail>("GET", `/api/counsels/${c.id}`));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "상담 내용을 열지 못했습니다.");
    }
  };

  const remove = (c: CounselDetail) =>
    window.confirm("이 상담 기록을 휴지통으로 옮길까요?") &&
    run(async () => {
      await api("DELETE", `/api/counsels/${c.id}`);
      setOpen(null);
    });

  if (!list) return error ? <p className="error">{error}</p> : <p className="muted">불러오는 중…</p>;
  const usedYears = new Set(list.year_end.map((c) => c.year));

  const row = (c: CounselSummary) => (
    <li key={c.id} className={`counsel ${open?.id === c.id ? "open" : ""}`}>
      <button className="link counsel-head" aria-expanded={open?.id === c.id} onClick={() => toggle(c)}>
        <span className="event-date">{c.held_on}</span>{" "}
        {c.kind === "year_end" ? (
          <strong>{c.year} 연말 상담</strong>
        ) : (
          <>
            <span className="tag">{SPECIAL_TYPE_LABEL[c.special_type as SpecialType] ?? ""}</span> <strong>{c.title}</strong>
          </>
        )}
        <span className="muted small"> · 상담자 {c.counselors}{c.file_count ? ` · 첨부 ${c.file_count}` : ""}</span>
      </button>
      {open?.id === c.id && (
        <CounselView
          c={open}
          onEdit={() => setEditing({ kind: open.kind, counsel: open })}
          onDelete={() => remove(open)}
          onFiles={async (files) => {
            for (const f of files) {
              const ok = await run(async () => setOpen(await upload<CounselDetail>(`/api/counsels/${open.id}/files`, f, {})));
              if (!ok) break;
            }
          }}
          onRemoveFile={(fid, name) =>
            window.confirm(`'${name}' 파일을 삭제할까요? 삭제한 파일은 복구할 수 없습니다.`) &&
            run(async () => {
              await api("DELETE", `/api/files/${fid}`);
              setOpen(await api<CounselDetail>("GET", `/api/counsels/${open.id}`));
            })
          }
        />
      )}
    </li>
  );

  return (
    <div className="counsels">
      <div className="row-item">
        <button className="secondary" onClick={() => setEditing({ kind: "year_end", counsel: null })}>연말 상담 추가</button>
        <button className="secondary" onClick={() => setEditing({ kind: "special", counsel: null })}>특별 상담 추가</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}

      {editing && (
        <CounselForm
          cardId={cardId}
          editing={editing}
          years={editing.counsel ? years : years.filter((y) => !usedYears.has(y))}
          onCancel={() => setEditing(null)}
          onSave={(body) =>
            run(async () => {
              const saved = editing.counsel
                ? await api<CounselDetail>("PUT", `/api/counsels/${editing.counsel.id}`, body)
                : await api<CounselDetail>("POST", `/api/cards/${cardId}/counsels`, body);
              setOpen(saved);
              setEditing(null);
            })
          }
        />
      )}

      <h4>연말 상담</h4>
      <ul className="plain counsel-list">
        {list.year_end.map(row)}
        {list.year_end.length === 0 && <li className="muted">기록이 없습니다.</li>}
      </ul>
      <h4>특별 상담</h4>
      <ul className="plain counsel-list">
        {list.special.map(row)}
        {list.special.length === 0 && <li className="muted">기록이 없습니다.</li>}
      </ul>

      <div className="deleted-events">
        <button className="link small" onClick={() => setShowDeleted(!showDeleted)}>
          삭제된 상담 {list.deleted.length}건 {showDeleted ? "숨기기" : "보기"}
        </button>
        {showDeleted && (
          <ul>
            {list.deleted.map((c) => (
              <li key={c.id} className="dim">
                [{c.held_on}] {c.kind === "year_end" ? `${c.year} 연말 상담` : `특별 상담 · ${c.title ?? ""}`}
                <span className="muted small"> · 삭제 {fmtDateTime(c.deleted_at)}</span>
                <button className="link small" onClick={() => run(() => api("POST", `/api/counsels/${c.id}/restore`))}>복구</button>
              </li>
            ))}
            {list.deleted.length === 0 && <li className="muted small">삭제된 상담이 없습니다.</li>}
          </ul>
        )}
      </div>
    </div>
  );
}

/** 연말 상담 화면에 함께 보여 주는 그 해 평가·연봉·보너스 */
export function YearContextBox({ ctx }: { ctx: YearContext }) {
  return (
    <div className="year-context" aria-label={`${ctx.year}년 평가·보상`}>
      <strong>{ctx.year}년</strong>{" "}
      평가 {ctx.grade ? <span className={`grade g-${ctx.grade}`}>{ctx.grade}</span> : <span className="muted">{ctx.evaluation_status === "in_progress" ? "진행 중" : "없음"}</span>}
      {" · "}연봉 변경{" "}
      {ctx.salary_changes.length === 0 ? (
        <span className="muted">없음</span>
      ) : (
        ctx.salary_changes.map((s, i) => (
          <span key={i}>
            {i > 0 && ", "}
            {s.effective_on} {SALARY_TYPE_LABEL[s.change_type]} {s.before ? `${won(s.before)} → ` : ""}{won(s.after)}
            {s.raise_rate !== null && ` (${pct(s.raise_rate)})`}
          </span>
        ))
      )}
      {" · "}보너스{" "}
      {ctx.bonuses.length === 0 ? (
        <span className="muted">없음</span>
      ) : (
        <>
          {ctx.bonuses.map((b) => `${BONUS_TYPE_LABEL[b.kind]} ${won(b.amount)}`).join(", ")} (합계 {won(ctx.bonus_total)})
        </>
      )}
    </div>
  );
}

function CounselView({ c, onEdit, onDelete, onFiles, onRemoveFile }: {
  c: CounselDetail;
  onEdit: () => void;
  onDelete: () => void;
  onFiles: (files: File[]) => void;
  onRemoveFile: (id: number, name: string) => void;
}) {
  return (
    <div className="counsel-body">
      {c.context && <YearContextBox ctx={c.context} />}
      <dl className="kv">
        <dt>상담 내용</dt>
        <dd className="pre">{c.content}</dd>
        {c.kind === "year_end" && (
          <>
            <dt>직원 의견·요청</dt>
            <dd className="pre">{c.opinion || <span className="muted">-</span>}</dd>
          </>
        )}
        <dt>{c.kind === "year_end" ? "합의·후속 조치" : "후속 조치"}</dt>
        <dd className="pre">{c.follow_up || <span className="muted">-</span>}</dd>
      </dl>
      <p className="muted small">
        작성 {c.created_by ?? ""} {fmtDateTime(c.created_at)}
        {c.updated_at && ` · 수정 ${c.updated_by ?? ""} ${fmtDateTime(c.updated_at)}`}
      </p>
      <ul className="plain">
        {c.files.map((f) => (
          <li key={f.id}>
            <a href={fileUrl(f, true)} target="_blank" rel="noopener noreferrer">{f.original_name}</a>{" "}
            <span className="muted small">{fmtSize(f.size)}</span>{" "}
            <a className="small" href={fileUrl(f)}>다운로드</a>{" "}
            <button className="link small" onClick={() => onRemoveFile(f.id, f.original_name)}>삭제</button>
          </li>
        ))}
      </ul>
      <DropZone label="첨부파일을 끌어다 놓거나 눌러서 선택" onFiles={onFiles} />
      <div className="row-item">
        <button className="secondary" onClick={onEdit}>수정</button>
        <button className="secondary" onClick={onDelete}>삭제</button>
      </div>
      {c.revisions.length > 0 && (
        <details className="small">
          <summary>수정 이력 {c.revisions.length}건</summary>
          <ul>
            {c.revisions.map((r, i) => (
              <li key={i}>
                {fmtDateTime(r.edited_at)} {r.edited_by ?? ""} 수정 전: [{r.held_on}] {r.title ? `${r.title} · ` : ""}상담자 {r.counselors}
                <div className="pre">{r.content}</div>
                {r.opinion && <div className="pre">의견: {r.opinion}</div>}
                {r.follow_up && <div className="pre">후속 조치: {r.follow_up}</div>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function CounselForm({ cardId, editing, years, onCancel, onSave }: {
  cardId: number;
  editing: Editing;
  years: number[];
  onCancel: () => void;
  onSave: (body: CounselInput) => void;
}) {
  const c = editing.counsel;
  const yearEnd = editing.kind === "year_end";
  const [year, setYear] = useState<number | null>(c ? c.year : years[0] ?? null);
  const [heldOn, setHeldOn] = useState(c?.held_on ?? todayStr());
  const [specialType, setSpecialType] = useState<SpecialType>(c?.special_type ?? "grievance");
  const [title, setTitle] = useState(c?.title ?? "");
  const [counselors, setCounselors] = useState(c?.counselors ?? "");
  const [content, setContent] = useState(c?.content ?? "");
  const [opinion, setOpinion] = useState(c?.opinion ?? "");
  const [followUp, setFollowUp] = useState(c?.follow_up ?? "");
  const [ctx, setCtx] = useState<YearContext | null>(null);

  useEffect(() => {
    if (!yearEnd || !year) return setCtx(null);
    api<YearContext>("GET", `/api/cards/${cardId}/year-context/${year}`).then(setCtx).catch(() => setCtx(null));
  }, [cardId, year, yearEnd]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSave({
      kind: editing.kind,
      held_on: heldOn,
      year: yearEnd ? year : null,
      special_type: yearEnd ? null : specialType,
      title: yearEnd ? null : title,
      counselors,
      content,
      opinion: yearEnd ? opinion || null : null,
      follow_up: followUp || null,
    });
  };

  return (
    <form className="counsel-form section" onSubmit={submit} aria-label={yearEnd ? "연말 상담" : "특별 상담"}>
      <h4>{yearEnd ? "연말 상담" : "특별 상담"} {c ? "수정" : "추가"}</h4>
      <p className="notice" role="note">{SENSITIVE_NOTICE}</p>
      <div className="row-item wrap">
        {yearEnd ? (
          <label>
            상담 연도{" "}
            <select aria-label="상담 연도" value={year ?? ""} onChange={(e) => setYear(Number(e.target.value))} required>
              {years.length === 0 && <option value="">선택할 연도 없음</option>}
              {years.map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
          </label>
        ) : (
          <label>
            유형{" "}
            <select aria-label="상담 유형" value={specialType} onChange={(e) => setSpecialType(e.target.value as SpecialType)}>
              {Object.entries(SPECIAL_TYPE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
        )}
        <label>상담일 <input type="date" aria-label="상담일" value={heldOn} onChange={(e) => setHeldOn(e.target.value)} required /></label>
        <label>상담자 <input aria-label="상담자" placeholder="여러 명이면 쉼표로 구분" value={counselors} onChange={(e) => setCounselors(e.target.value)} required /></label>
      </div>
      {yearEnd && ctx && <YearContextBox ctx={ctx} />}
      {!yearEnd && (
        <label className="field">
          <span>제목</span>
          <input aria-label="제목" value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} />
        </label>
      )}
      <label className="field">
        <span>상담 내용</span>
        <textarea aria-label="상담 내용" rows={6} value={content} onChange={(e) => setContent(e.target.value)} required />
      </label>
      {yearEnd && (
        <label className="field">
          <span>직원 의견·요청 사항</span>
          <textarea aria-label="직원 의견·요청 사항" rows={3} value={opinion} onChange={(e) => setOpinion(e.target.value)} />
        </label>
      )}
      <label className="field">
        <span>{yearEnd ? "합의·후속 조치" : "후속 조치"}</span>
        <textarea aria-label="후속 조치" rows={3} value={followUp} onChange={(e) => setFollowUp(e.target.value)} />
      </label>
      <div className="form-actions">
        <button disabled={yearEnd && !year}>저장</button>
        <button type="button" className="secondary" onClick={onCancel}>취소</button>
      </div>
    </form>
  );
}
