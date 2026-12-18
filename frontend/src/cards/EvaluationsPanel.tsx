import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, EvalFile, Evaluation, Evaluations, Grade, upload } from "../api";
import { fileUrl } from "./FilesPanel";
import { FILE_ACCEPT, FILE_ACCEPT_LABEL, fmtDateTime, fmtSize } from "./labels";

const GRADES: Grade[] = ["A", "B", "C", "D"];
const KIND_LABEL = { eval_self: "자기평가", eval_leader: "팀장평가" } as const;

/** 연도별 평가 목록. 입사 연도부터 올해까지 한 줄씩, 누르면 펼쳐서 파일·등급을 다룬다. */
export function EvaluationsPanel({ cardId, reloadKey, onChanged }: { cardId: number; reloadKey: number; onChanged?: () => void }) {
  const [data, setData] = useState<Evaluations | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => api<Evaluations>("GET", `/api/cards/${cardId}/evaluations`).then(setData), [cardId]);
  useEffect(() => {
    load().catch(() => setError("평가를 불러오지 못했습니다."));
  }, [load, reloadKey]);

  const apply = (d: Evaluations) => {
    setData(d);
    onChanged?.();
  };

  if (!data) return error ? <p className="error">{error}</p> : <p className="muted">불러오는 중…</p>;
  const byYear = new Map(data.items.map((e) => [e.year, e]));

  return (
    <div className="evaluations">
      {error && <p className="error" role="alert">{error}</p>}
      <table className="table compact clickable">
        <thead>
          <tr><th>연도</th><th>상태</th><th>최종 등급</th><th>자기평가</th><th>팀장평가</th><th>확정일</th></tr>
        </thead>
        <tbody>
          {data.years.map((y) => {
            const e = byYear.get(y);
            return [
              <tr key={y} onClick={() => setOpen(open === y ? null : y)} aria-expanded={open === y}>
                <td><strong>{y}</strong></td>
                <td>{!e ? <span className="muted">미입력</span> : e.status === "confirmed" ? "확정" : "진행중"}</td>
                <td>{e?.grade && e.status === "confirmed" ? <span className="grade">{e.grade}</span> : ""}</td>
                <td>{count(e, "eval_self")}</td>
                <td>{count(e, "eval_leader")}</td>
                <td>{e?.confirmed_on ?? ""}</td>
              </tr>,
              open === y && (
                <tr key={`${y}-edit`} className="expand">
                  <td colSpan={6}>
                    <EvaluationEditor cardId={cardId} year={y} ev={e} onSaved={apply} onError={setError} />
                  </td>
                </tr>
              ),
            ];
          })}
          {data.years.length === 0 && <tr><td colSpan={6} className="muted">재직 기간 정보가 없습니다.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

function count(e: Evaluation | undefined, kind: EvalFile["kind"]) {
  const n = e?.files.filter((f) => f.kind === kind).length ?? 0;
  return n ? `${n}개` : "";
}

export function EvaluationEditor({ cardId, year, ev, onSaved, onError }: {
  cardId: number;
  year: number;
  ev: Evaluation | undefined;
  onSaved: (d: Evaluations) => void;
  onError: (m: string) => void;
}) {
  const [leader, setLeader] = useState(ev?.leader_name ?? "");
  const [grade, setGrade] = useState<Grade | "">(ev?.grade ?? "");
  const [comment, setComment] = useState(ev?.comment ?? "");
  const [busy, setBusy] = useState(false);
  const confirmed = ev?.status === "confirmed";

  const run = async (fn: () => Promise<Evaluations>) => {
    onError("");
    setBusy(true);
    try {
      onSaved(await fn());
    } catch (e) {
      onError(e instanceof ApiError ? e.message : "저장하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  };
  const save = (confirm: boolean) =>
    run(() =>
      api<Evaluations>("PUT", `/api/cards/${cardId}/evaluations/${year}`, {
        leader_name: leader || null,
        grade: grade || null,
        comment: comment || null,
        confirm,
      }),
    );
  const send = (kind: EvalFile["kind"], file: File, replaces?: EvalFile) =>
    run(() =>
      upload<Evaluations>(`/api/cards/${cardId}/evaluations/${year}/files`, file, {
        kind,
        ...(replaces ? { replaces_id: String(replaces.id) } : {}),
      }),
    );
  const archive = (f: EvalFile) => {
    if (window.confirm(`'${f.original_name}'을(를) 지울까요? 파일은 '이전 버전'으로 남습니다.`))
      run(() => api<Evaluations>("POST", `/api/evaluation-files/${f.id}/archive`));
  };

  const canConfirm = !!grade && !!comment.trim();

  return (
    <div className="eval-editor" aria-label={`${year} 평가`}>
      <div className="eval-files">
        {(["eval_self", "eval_leader"] as const).map((kind) => (
          <div key={kind}>
            <h4>{KIND_LABEL[kind]} 파일</h4>
            {kind === "eval_leader" && (
              <label className="inline">평가한 팀장<input aria-label="평가한 팀장" value={leader} onChange={(e) => setLeader(e.target.value)} maxLength={100} /></label>
            )}
            <ul className="plain">
              {ev?.files.filter((f) => f.kind === kind).map((f) => (
                <li key={f.id}>
                  <a href={fileUrl(f, f.previewable)} target={f.previewable ? "_blank" : undefined} rel="noopener noreferrer">{f.original_name}</a>
                  <span className="muted small"> {fmtSize(f.size)} · {f.uploaded_by ?? ""} {fmtDateTime(f.uploaded_at)}</span>
                  <FilePick label="교체" onFile={(file) => send(kind, file, f)} />
                  <button className="link small" onClick={() => archive(f)}>삭제</button>
                </li>
              ))}
            </ul>
            <FilePick label={`+ ${KIND_LABEL[kind]} 파일 추가`} onFile={(file) => send(kind, file)} />
          </div>
        ))}
      </div>

      <div className="eval-final">
        <h4>최종 평가 {confirmed && <span className="muted small">확정 {ev?.confirmed_on} · {ev?.confirmed_by ?? ""}</span>}</h4>
        <div className="row-item">
          <span className="muted">등급</span>
          <div role="radiogroup" aria-label="최종 등급" className="status-filter">
            {GRADES.map((g) => (
              <button key={g} type="button" role="radio" aria-checked={grade === g} className={grade === g ? "chip on" : "chip"} onClick={() => setGrade(g)}>{g}</button>
            ))}
          </div>
        </div>
        <textarea aria-label="최종 평가 코멘트" rows={4} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="최종 평가 코멘트(확정 시 필수)" />
        {ev?.compensation && (
          <p className="muted small">
            그 해 보상: 연봉 인상률 {ev.compensation.raise_rate === null ? "-" : `${ev.compensation.raise_rate.toFixed(2)}%`} ·
            보너스 {ev.compensation.bonus_total === null ? "-" : `${ev.compensation.bonus_total.toLocaleString("ko-KR")}원`}
          </p>
        )}
        <div className="form-actions">
          {confirmed ? (
            <button disabled={busy || !canConfirm} onClick={() => save(false)}>수정 저장</button>
          ) : (
            <>
              <button className="secondary" disabled={busy} onClick={() => save(false)}>임시 저장</button>
              <button disabled={busy || !canConfirm} onClick={() => save(true)}>확정</button>
            </>
          )}
        </div>
        {confirmed && <p className="muted small">확정 후 수정하면 이전 등급·코멘트가 수정 이력으로 남습니다.</p>}

        {ev && ev.revisions.length > 0 && (
          <details className="small">
            <summary>수정 이력 {ev.revisions.length}건</summary>
            <ul>{ev.revisions.map((r, i) => <li key={i}>{fmtDateTime(r.edited_at)} {r.edited_by ?? ""} 수정 전: {r.grade} — <span className="pre">{r.comment}</span></li>)}</ul>
          </details>
        )}
        {ev && ev.previous_files.length > 0 && (
          <details className="small">
            <summary>이전 버전 파일 {ev.previous_files.length}개</summary>
            <ul>
              {ev.previous_files.map((f) => (
                <li key={f.id}>
                  [{KIND_LABEL[f.kind]}] <a href={fileUrl(f)}>{f.original_name}</a>
                  <span className="muted"> · {fmtDateTime(f.superseded_at)} {f.superseded_by ?? ""} 교체·삭제</span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </div>
  );
}

function FilePick({ label, onFile }: { label: string; onFile: (f: File) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <>
      <button type="button" className="link small" onClick={() => ref.current?.click()}>{label}</button>
      <input
        ref={ref}
        type="file"
        hidden
        accept={FILE_ACCEPT}
        aria-label={label}
        title={FILE_ACCEPT_LABEL}
        onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ""; }}
      />
    </>
  );
}
