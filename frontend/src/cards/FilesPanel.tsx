import { DragEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, CardFile, DocType, upload } from "../api";
import { DOC_TYPE_LABEL, FILE_ACCEPT, FILE_ACCEPT_LABEL, fmtDateTime, fmtSize } from "./labels";

/** 파일 끌어다 놓기 영역(입사 서류·첨부 공용) */
export function DropZone({ onFiles, label }: { onFiles: (files: File[]) => void; label: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    onFiles(Array.from(e.dataTransfer.files));
  };
  return (
    <div
      className={`dropzone ${over ? "over" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
      onClick={() => input.current?.click()}
      role="button"
      tabIndex={0}
      aria-label={label}
    >
      {label} <span className="muted small">({FILE_ACCEPT_LABEL})</span>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        accept={FILE_ACCEPT}
        data-testid="file-input"
        onChange={(e) => { onFiles(Array.from(e.target.files ?? [])); e.target.value = ""; }}
      />
    </div>
  );
}

export function fileUrl(f: CardFile, inline = false) {
  return `/api/files/${f.id}/content${inline ? "?inline=true" : ""}`;
}

/** 카드 상세의 입사 서류·첨부파일. 서류 종류를 고른 뒤 끌어다 놓거나 눌러서 올린다. */
export function FilesPanel({ cardId, category, employments, onChanged }: {
  cardId: number;
  category: "onboarding" | "attachment";
  employments?: { id: number; hired_on: string }[];
  onChanged?: () => void;
}) {
  const [files, setFiles] = useState<CardFile[]>([]);
  const [docType, setDocType] = useState<DocType>("resume");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () => api<CardFile[]>("GET", `/api/cards/${cardId}/files`).then((all) => setFiles(all.filter((f) => f.category === category))),
    [cardId, category],
  );
  useEffect(() => {
    load().catch(() => setError("파일 목록을 불러오지 못했습니다."));
  }, [load]);

  const send = async (list: File[]) => {
    setError("");
    setBusy(true);
    const fails: string[] = [];
    for (const f of list) {
      try {
        await upload(`/api/cards/${cardId}/files`, f, category === "onboarding" ? { category, doc_type: docType } : { category });
      } catch (e) {
        fails.push(`${f.name}: ${e instanceof ApiError ? e.message : "올리지 못했습니다."}`);
      }
    }
    setBusy(false);
    if (fails.length) setError(fails.join("\n"));
    await load();
    onChanged?.();
  };

  const remove = async (f: CardFile) => {
    if (!window.confirm(`'${f.original_name}' 파일을 삭제할까요? 복구할 수 없습니다.`)) return;
    try {
      await api("DELETE", `/api/files/${f.id}`);
      await load();
      onChanged?.();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "삭제하지 못했습니다.");
    }
  };

  const periodLabel = (id: number | null) => {
    if (!employments || employments.length < 2 || id === null) return "";
    const e = employments.find((x) => x.id === id);
    return e ? `${e.hired_on} 입사` : "";
  };

  return (
    <div className="files-panel">
      <div className="row-item">
        {category === "onboarding" && (
          <select aria-label="서류 종류" value={docType} onChange={(e) => setDocType(e.target.value as DocType)}>
            {Object.entries(DOC_TYPE_LABEL).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        )}
        <DropZone label={busy ? "올리는 중…" : "파일을 끌어다 놓거나 눌러서 선택"} onFiles={send} />
      </div>
      {error && <p className="error pre" role="alert">{error}</p>}
      <table className="table compact">
        <tbody>
          {files.map((f) => (
            <tr key={f.id}>
              {category === "onboarding" && <td><span className="tag">{f.doc_type ? DOC_TYPE_LABEL[f.doc_type] : ""}</span></td>}
              <td className="wrap">
                {f.previewable ? (
                  <a href={fileUrl(f, true)} target="_blank" rel="noopener noreferrer">{f.original_name}</a>
                ) : (
                  f.original_name
                )}
              </td>
              <td className="muted small">{fmtSize(f.size)}</td>
              <td className="muted small">{periodLabel(f.employment_id)}</td>
              <td className="muted small">{f.uploaded_by ?? ""} · {fmtDateTime(f.uploaded_at)}</td>
              <td>
                <div className="actions">
                  <a className="small" href={fileUrl(f)}>다운로드</a>
                  <button className="link small" onClick={() => remove(f)}>삭제</button>
                </div>
              </td>
            </tr>
          ))}
          {files.length === 0 && <tr><td className="muted">첨부한 파일이 없습니다.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
