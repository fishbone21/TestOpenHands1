import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, Bonus, BonusInput, Compensation, RaiseGuide, Salary, SalaryInput } from "../api";
import { MoneyInput } from "../components/MoneyInput";
import { BONUS_TYPE_LABEL, diffPp, fmtDateTime, pct, raiseRate, SALARY_TYPE_LABEL, todayStr, won } from "./labels";

/** 평가 연도 선택지: 첫 입사 연도 ~ 올해(서버와 같은 규칙) */
export function evalYears(employments: { hired_on: string }[]): number[] {
  if (!employments.length) return [];
  const first = Math.min(...employments.map((e) => Number(e.hired_on.slice(0, 4))));
  const last = Math.max(new Date().getFullYear(), first);
  return Array.from({ length: last - first + 1 }, (_, i) => last - i);
}

/** 연봉·보너스. 민감 정보라 기본으로 접어 두고, 펼칠 때 불러온다(열람은 감사 로그에 남는다). */
export function CompensationPanel({ cardId, years, reloadKey, onChanged, shown: shownProp, onShow }: {
  cardId: number;
  years: number[];
  reloadKey: number;
  onChanged?: () => void;
  /** 카드 화면 전체에서 금액 표시를 함께 켜고 끌 때 사용 */
  shown?: boolean;
  onShow?: (v: boolean) => void;
}) {
  const [shownLocal, setShownLocal] = useState(false);
  const shown = shownProp ?? shownLocal;
  const setShown = (v: boolean) => (onShow ? onShow(v) : setShownLocal(v));
  const [data, setData] = useState<Compensation | null>(null);
  const [error, setError] = useState("");
  const [editSalary, setEditSalary] = useState<Salary | "new" | null>(null);
  const [editBonus, setEditBonus] = useState<Bonus | "new" | null>(null);

  const load = useCallback(() => api<Compensation>("GET", `/api/cards/${cardId}/compensation`).then(setData), [cardId]);
  useEffect(() => {
    if (shown) load().catch(() => setError("연봉·보너스를 불러오지 못했습니다."));
  }, [shown, load, reloadKey]);

  const run = async (fn: () => Promise<Compensation>) => {
    setError("");
    try {
      setData(await fn());
      onChanged?.();
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했습니다.");
      return false;
    }
  };

  if (!shown)
    return (
      <p>
        <button className="secondary" onClick={() => setShown(true)}>연봉·보너스 보기</button>
        <span className="muted small"> 열람 기록이 남습니다.</span>
      </p>
    );
  if (!data) return error ? <p className="error">{error}</p> : <p className="muted">불러오는 중…</p>;

  const removeSalary = (s: Salary) =>
    window.confirm(`${s.effective_on} 연봉 기록을 휴지통으로 옮길까요?`) && run(() => api("DELETE", `/api/salary-changes/${s.id}`));
  const removeBonus = (b: Bonus) =>
    window.confirm(`${b.paid_on} 보너스 기록을 휴지통으로 옮길까요?`) && run(() => api("DELETE", `/api/bonuses/${b.id}`));

  return (
    <div className="compensation">
      <div className="row-item">
        <strong>현재 연봉 {won(data.current_salary)}</strong>
        {data.current_since && <span className="muted small">({data.current_since} 적용)</span>}
        {data.scheduled && <span className="tag">예정 {data.scheduled.effective_on} → {won(data.scheduled.after)}</span>}
        <button className="link small" onClick={() => setShown(false)}>접기</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}

      <h4>연봉 변경 <button className="link small" onClick={() => setEditSalary("new")}>+ 추가</button></h4>
      {editSalary && (
        <SalaryForm
          cardId={cardId}
          years={years}
          existing={editSalary === "new" ? null : editSalary}
          history={data.salary_changes}
          onCancel={() => setEditSalary(null)}
          onSave={async (body) => {
            const ok = await run(() =>
              editSalary === "new"
                ? api("POST", `/api/cards/${cardId}/salary-changes`, body)
                : api("PUT", `/api/salary-changes/${editSalary.id}`, body),
            );
            if (ok) setEditSalary(null);
          }}
        />
      )}
      <table className="table compact">
        <thead>
          <tr><th>적용일</th><th>구분</th><th>변경 전</th><th>변경 후</th><th>인상률</th><th>연결 평가</th><th>권장 인상률</th><th>메모</th><th></th></tr>
        </thead>
        <tbody>
          {data.salary_changes.map((s) => (
            <tr key={s.id}>
              <td>{s.effective_on}{s.scheduled && <span className="tag">예정</span>}</td>
              <td>{SALARY_TYPE_LABEL[s.change_type]}</td>
              <td className="num">{s.before === null ? "" : won(s.before)}</td>
              <td className="num"><strong>{won(s.after)}</strong></td>
              <td className="num">{pct(s.raise_rate)}</td>
              <td>{s.eval_year ? `${s.eval_year} ${s.eval_grade ?? "(미확정)"}` : ""}</td>
              <td>{s.guideline_rate === null ? "" : <>{pct(s.guideline_rate)} <span className="muted small">{diffPp(s.diff_pp)}</span></>}</td>
              <td className="wrap">
                {s.memo ?? ""}
                {s.revisions.length > 0 && (
                  <details className="small">
                    <summary>수정 이력 {s.revisions.length}건</summary>
                    <ul>{s.revisions.map((r, i) => <li key={i}>{fmtDateTime(r.edited_at)} {r.edited_by ?? ""} 수정 전: {r.effective_on} {SALARY_TYPE_LABEL[r.change_type]} {r.before === null ? "" : `${won(r.before)} → `}{won(r.after)}</li>)}</ul>
                  </details>
                )}
              </td>
              <td><div className="actions">
                <button className="link small" onClick={() => setEditSalary(s)}>수정</button>
                <button className="link small" onClick={() => removeSalary(s)}>삭제</button>
              </div></td>
            </tr>
          ))}
          {data.salary_changes.length === 0 && <tr><td colSpan={9} className="muted">연봉 기록이 없습니다.</td></tr>}
        </tbody>
      </table>

      <h4>보너스 <button className="link small" onClick={() => setEditBonus("new")}>+ 추가</button></h4>
      {editBonus && (
        <BonusForm
          years={years}
          existing={editBonus === "new" ? null : editBonus}
          onCancel={() => setEditBonus(null)}
          onSave={async (body) => {
            const ok = await run(() =>
              editBonus === "new" ? api("POST", `/api/cards/${cardId}/bonuses`, body) : api("PUT", `/api/bonuses/${editBonus.id}`, body),
            );
            if (ok) setEditBonus(null);
          }}
        />
      )}
      <table className="table compact">
        <thead><tr><th>지급일</th><th>구분</th><th>금액</th><th>연결 평가</th><th>메모</th><th></th></tr></thead>
        <tbody>
          {data.bonuses.map((b) => (
            <tr key={b.id}>
              <td>{b.paid_on}</td>
              <td>{BONUS_TYPE_LABEL[b.kind]}</td>
              <td className="num"><strong>{won(b.amount)}</strong></td>
              <td>{b.eval_year ? `${b.eval_year} ${b.eval_grade ?? "(미확정)"}` : ""}</td>
              <td className="wrap">
                {b.memo ?? ""}
                {b.revisions.length > 0 && (
                  <details className="small">
                    <summary>수정 이력 {b.revisions.length}건</summary>
                    <ul>{b.revisions.map((r, i) => <li key={i}>{fmtDateTime(r.edited_at)} {r.edited_by ?? ""} 수정 전: {r.paid_on} {BONUS_TYPE_LABEL[r.kind]} {won(r.amount)}</li>)}</ul>
                  </details>
                )}
              </td>
              <td><div className="actions">
                <button className="link small" onClick={() => setEditBonus(b)}>수정</button>
                <button className="link small" onClick={() => removeBonus(b)}>삭제</button>
              </div></td>
            </tr>
          ))}
          {data.bonuses.length === 0 && <tr><td colSpan={6} className="muted">보너스 기록이 없습니다.</td></tr>}
        </tbody>
      </table>
      {data.bonus_by_year.length > 0 && (
        <table className="table compact narrow-table">
          <thead><tr><th>연도</th><th>보너스 합계</th><th>연말 기준 연봉</th><th>연봉 대비</th></tr></thead>
          <tbody>
            {data.bonus_by_year.map((y) => (
              <tr key={y.year}><td>{y.year}</td><td className="num">{won(y.total)}</td><td className="num">{won(y.year_end_salary)}</td><td className="num">{y.ratio === null ? "-" : `${y.ratio.toFixed(2)}%`}</td></tr>
            ))}
          </tbody>
        </table>
      )}

      {(data.deleted_salary_changes.length > 0 || data.deleted_bonuses.length > 0) && (
        <details className="small">
          <summary>삭제된 기록 {data.deleted_salary_changes.length + data.deleted_bonuses.length}건</summary>
          <ul>
            {data.deleted_salary_changes.map((s) => (
              <li key={`s${s.id}`} className="dim">
                연봉 {s.effective_on} {SALARY_TYPE_LABEL[s.change_type]} {won(s.after)}{" "}
                <button className="link small" onClick={() => run(() => api("POST", `/api/salary-changes/${s.id}/restore`))}>복구</button>
              </li>
            ))}
            {data.deleted_bonuses.map((b) => (
              <li key={`b${b.id}`} className="dim">
                보너스 {b.paid_on} {BONUS_TYPE_LABEL[b.kind]} {won(b.amount)}{" "}
                <button className="link small" onClick={() => run(() => api("POST", `/api/bonuses/${b.id}/restore`))}>복구</button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** 직전 기록의 변경 후 연봉(변경 전 자동 채움용) */
export function previousSalary(history: Salary[], effectiveOn: string, excludeId?: number): number | null {
  const prev = history
    .filter((s) => s.id !== excludeId && s.effective_on < effectiveOn)
    .sort((a, b) => (a.effective_on < b.effective_on ? 1 : -1))[0];
  return prev ? prev.after : null;
}

export function SalaryForm({ cardId, years, existing, history, onSave, onCancel }: {
  cardId: number;
  years: number[];
  existing: Salary | null;
  history: Salary[];
  onSave: (b: SalaryInput) => void;
  onCancel: () => void;
}) {
  const [f, setF] = useState<SalaryInput>(
    existing
      ? { effective_on: existing.effective_on, change_type: existing.change_type, before: existing.before, after: existing.after, eval_year: existing.eval_year, memo: existing.memo }
      : { effective_on: todayStr(), change_type: history.length ? "regular" : "initial", before: previousSalary(history, todayStr()), after: 0, eval_year: null, memo: null },
  );
  const [beforeTouched, setBeforeTouched] = useState(!!existing);
  const [guide, setGuide] = useState<RaiseGuide | null>(null);
  const set = <K extends keyof SalaryInput>(k: K, v: SalaryInput[K]) => setF((p) => ({ ...p, [k]: v }));
  const initial = f.change_type === "initial";

  // 적용일을 바꾸면 변경 전 연봉을 직전 기록에서 다시 채운다(직접 고치기 전까지)
  useEffect(() => {
    if (!beforeTouched && !initial) setF((p) => ({ ...p, before: previousSalary(history, p.effective_on, existing?.id) }));
  }, [f.effective_on, initial, beforeTouched, history, existing]);

  useEffect(() => {
    if (f.eval_year === null) return setGuide(null);
    // 권장 인상률은 인상이 적용되는 연도(적용일의 연도)의 표를 쓴다
    const apply = f.effective_on ? `&apply_year=${f.effective_on.slice(0, 4)}` : "";
    api<RaiseGuide>("GET", `/api/cards/${cardId}/raise-guide?eval_year=${f.eval_year}${apply}`).then(setGuide).catch(() => setGuide(null));
  }, [cardId, f.eval_year, f.effective_on]);

  const rate = initial ? null : raiseRate(f.before, f.after || null);
  const refAmount = guide?.rate !== null && guide?.rate !== undefined && f.before ? Math.round(f.before * (1 + guide.rate / 100)) : null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSave({ ...f, before: initial ? null : f.before });
  };

  return (
    <form className="inline-box" onSubmit={submit} aria-label="연봉 기록">
      <div className="row-item wrap">
        <label className="inline">적용일 *<input type="date" value={f.effective_on} onChange={(e) => set("effective_on", e.target.value)} required /></label>
        <label className="inline">구분 *
          <select value={f.change_type} onChange={(e) => set("change_type", e.target.value as SalaryInput["change_type"])}>
            {Object.entries(SALARY_TYPE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
        {!initial && (
          <label className="inline">변경 전 *<MoneyInput aria-label="변경 전 연봉" value={f.before} onChange={(v) => { setBeforeTouched(true); set("before", v); }} required /></label>
        )}
        <label className="inline">변경 후 *<MoneyInput aria-label="변경 후 연봉" value={f.after || null} onChange={(v) => set("after", v ?? 0)} required /></label>
        <span className="muted">인상률 <strong>{pct(rate)}</strong></span>
      </div>
      <div className="row-item wrap">
        <label className="inline">연결 평가
          <select aria-label="연결 평가 연도" value={f.eval_year ?? ""} onChange={(e) => set("eval_year", e.target.value ? Number(e.target.value) : null)}>
            <option value="">없음</option>
            {years.map((y) => <option key={y} value={y}>{y}년 평가</option>)}
          </select>
        </label>
        {guide && (
          <span className="muted small" role="note">
            {guide.grade === null
              ? `${guide.eval_year}년 평가가 아직 확정되지 않았습니다.`
              : guide.rate === null
                ? `${guide.eval_year} 평가 ${guide.grade} · 권장 인상률 미설정`
                : `${guide.eval_year} 평가 ${guide.grade} · 권장 인상률 ${pct(guide.rate)} (${guide.table_year}년 적용 표)` +
                  (refAmount ? ` · 참고 금액 ${won(refAmount)}` : "") +
                  (rate !== null ? ` · ${diffPp(Math.round((rate - guide.rate) * 100) / 100)}` : "")}
          </span>
        )}
      </div>
      <div className="row-item">
        <input aria-label="메모" className="grow" placeholder="메모(결정 근거 등)" value={f.memo ?? ""} onChange={(e) => set("memo", e.target.value || null)} />
        <button disabled={!f.after || (!initial && !f.before)}>{existing ? "수정 저장" : "저장"}</button>
        <button type="button" className="secondary" onClick={onCancel}>취소</button>
      </div>
      <p className="muted small">권장 인상률과 참고 금액은 참고용이며 금액을 자동으로 채우지 않습니다.</p>
    </form>
  );
}

function BonusForm({ years, existing, onSave, onCancel }: {
  years: number[];
  existing: Bonus | null;
  onSave: (b: BonusInput) => void;
  onCancel: () => void;
}) {
  const [f, setF] = useState<BonusInput>(
    existing
      ? { paid_on: existing.paid_on, kind: existing.kind, amount: existing.amount, eval_year: existing.eval_year, memo: existing.memo }
      : { paid_on: todayStr(), kind: "performance", amount: 0, eval_year: null, memo: null },
  );
  const set = <K extends keyof BonusInput>(k: K, v: BonusInput[K]) => setF((p) => ({ ...p, [k]: v }));
  return (
    <form className="inline-box" onSubmit={(e) => { e.preventDefault(); onSave(f); }} aria-label="보너스 기록">
      <div className="row-item wrap">
        <label className="inline">지급일 *<input type="date" value={f.paid_on} onChange={(e) => set("paid_on", e.target.value)} required /></label>
        <label className="inline">구분 *
          <select value={f.kind} onChange={(e) => set("kind", e.target.value as BonusInput["kind"])}>
            {Object.entries(BONUS_TYPE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
        <label className="inline">금액 *<MoneyInput aria-label="보너스 금액" value={f.amount || null} onChange={(v) => set("amount", v ?? 0)} required /></label>
        <label className="inline">연결 평가
          <select value={f.eval_year ?? ""} onChange={(e) => set("eval_year", e.target.value ? Number(e.target.value) : null)}>
            <option value="">없음</option>
            {years.map((y) => <option key={y} value={y}>{y}년 평가</option>)}
          </select>
        </label>
      </div>
      <div className="row-item">
        <input aria-label="보너스 메모" className="grow" placeholder="메모" value={f.memo ?? ""} onChange={(e) => set("memo", e.target.value || null)} />
        <button disabled={!f.amount}>{existing ? "수정 저장" : "저장"}</button>
        <button type="button" className="secondary" onClick={onCancel}>취소</button>
      </div>
    </form>
  );
}
