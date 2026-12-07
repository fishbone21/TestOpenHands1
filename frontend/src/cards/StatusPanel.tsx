import { FormEvent, useState } from "react";
import { api, ApiError, Card, CardStatus } from "../api";
import { EXIT_REASON_LABEL, missingForTransition, STATUS_LABEL, todayStr } from "./labels";

/** 상태 전환. 관리자가 직접 고르며, 전환마다 필수 입력값이 채워져야 저장 버튼이 눌린다. */
export function StatusPanel({ card, onChanged }: { card: Card; onChanged: (c: Card) => void }) {
  const [to, setTo] = useState<CardStatus | "">("");
  const [f, setF] = useState({
    hired_on: todayStr(), department: card.department ?? "", position: card.position ?? "",
    left_on: todayStr(), exit_reason: "", exit_memo: "", hold_reason: "", hold_review_on: "", memo: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f, val: string) => setF((p) => ({ ...p, [k]: val }));

  if (card.allowed_transitions.length === 0) return null;
  const missing = to ? missingForTransition(to, f) : [];

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!to || missing.length) return;
    setBusy(true);
    setError("");
    const body: Record<string, string | null> = { to, memo: f.memo || null };
    if (to === "employed") Object.assign(body, { hired_on: f.hired_on, department: f.department, position: f.position });
    if (to === "left") Object.assign(body, { left_on: f.left_on, exit_reason: f.exit_reason, exit_memo: f.exit_memo || null });
    if (to === "on_hold") Object.assign(body, { hold_reason: f.hold_reason, hold_review_on: f.hold_review_on });
    try {
      const c = await api<Card>("POST", `/api/cards/${card.id}/status`, body);
      setTo("");
      onChanged(c);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "상태를 바꾸지 못했습니다.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="status-panel" onSubmit={submit} aria-label="상태 변경">
      <div className="row-item">
        <span className="muted">상태 변경</span>
        <select aria-label="바꿀 상태" value={to} onChange={(e) => { setTo(e.target.value as CardStatus); setError(""); }}>
          <option value="">선택</option>
          {card.allowed_transitions.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}{card.status === "left" && s === "employed" ? "(재입사)" : card.status === "rejected" && s === "applying" ? "(재지원)" : ""}
            </option>
          ))}
        </select>
        {to === "employed" && (
          <>
            <label className="inline">입사일 *<input type="date" value={f.hired_on} onChange={(e) => set("hired_on", e.target.value)} /></label>
            <label className="inline">부서 *<input value={f.department} onChange={(e) => set("department", e.target.value)} /></label>
            <label className="inline">보직 *<input value={f.position} onChange={(e) => set("position", e.target.value)} /></label>
          </>
        )}
        {to === "left" && (
          <>
            <label className="inline">퇴사일 *<input type="date" value={f.left_on} onChange={(e) => set("left_on", e.target.value)} /></label>
            <label className="inline">사유 *
              <select value={f.exit_reason} onChange={(e) => set("exit_reason", e.target.value)}>
                <option value="">선택</option>
                {Object.entries(EXIT_REASON_LABEL).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </select>
            </label>
            <label className="inline">퇴사 메모<input value={f.exit_memo} onChange={(e) => set("exit_memo", e.target.value)} /></label>
          </>
        )}
        {to === "on_hold" && (
          <>
            <label className="inline">보류 사유 *<input value={f.hold_reason} onChange={(e) => set("hold_reason", e.target.value)} /></label>
            <label className="inline">재검토일 *<input type="date" value={f.hold_review_on} onChange={(e) => set("hold_review_on", e.target.value)} /></label>
          </>
        )}
        {to && <input aria-label="메모" placeholder="메모(선택)" value={f.memo} onChange={(e) => set("memo", e.target.value)} />}
        {to && <button disabled={busy || missing.length > 0}>변경</button>}
      </div>
      {to && missing.length > 0 && <p className="muted small">입력 필요: {missing.join(", ")}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  );
}
