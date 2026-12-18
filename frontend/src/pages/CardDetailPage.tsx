import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { api, ApiError, Card, Department } from "../api";
import { CompensationPanel, evalYears } from "../cards/CompensationPanel";
import { EvaluationsPanel } from "../cards/EvaluationsPanel";
import { FilesPanel } from "../cards/FilesPanel";
import { EMPLOYMENT_TYPE_LABEL, EXIT_REASON_LABEL, fmtDateTime, STATUS_LABEL, todayStr, ymRange } from "../cards/labels";
import { CounselsPanel } from "../cards/CounselsPanel";
import { HistoryPanel } from "../cards/HistoryPanel";
import { StatusPanel } from "../cards/StatusPanel";
import { YearlySummary } from "../cards/YearlySummary";
import { departmentOptions, useDepartments } from "../cards/useDepartments";
import { navigate } from "../router";

/** 카드 상세: 기본 정보, 히스토리, 연도별 요약, 평가·보상·상담, 입사 서류·첨부, 삭제 */
export function CardDetailPage({ cardId }: { cardId: number }) {
  const [card, setCard] = useState<Card | null>(null);
  const departments = useDepartments();
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [showDelete, setShowDelete] = useState(false);
  // 연봉·보너스 금액 표시(기본 숨김). 켜면 보상·히스토리·요약표에 함께 보이고 열람 기록이 남는다.
  const [amounts, setAmounts] = useState(false);

  const load = useCallback(() => api<Card>("GET", `/api/cards/${cardId}`).then(setCard), [cardId]);
  useEffect(() => {
    load().catch((e) => setError(e instanceof ApiError && e.status === 404 ? "카드를 찾을 수 없습니다." : "카드를 불러오지 못했습니다."));
  }, [load]);

  const changed = (c: Card, m: string) => {
    setCard(c);
    setMsg(m);
    setError("");
    setReloadKey((k) => k + 1); // 히스토리 새로고침(시스템 기록 반영)
  };
  const refresh = () => {
    setReloadKey((k) => k + 1);
    load().catch(() => undefined);
  };

  if (!card) return <section>{error ? <p className="error">{error}</p> : <p className="muted">불러오는 중…</p>}</section>;

  return (
    <section className="card-detail">
      <div className="detail-head">
        <button className="link small" onClick={() => navigate("/cards")}>← 목록</button>
        <h2>
          {card.name} <span className={`badge st-${card.status}`}>{STATUS_LABEL[card.status]}</span>
          <span className="muted small"> {card.department} · {card.position}{card.employee_no ? ` · ${card.employee_no}` : ""}</span>
        </h2>
        <div className="actions">
          <button className="secondary" onClick={() => navigate(`/cards/${card.id}/edit`)}>기본 정보 수정</button>
          <button className="secondary" onClick={() => setShowDelete(true)}>삭제</button>
        </div>
      </div>
      {msg && <p className="notice" role="status">{msg}</p>}
      {error && <p className="error" role="alert">{error}</p>}

      <StatusPanel key={card.status} card={card} departments={departments} onChanged={(c) => changed(c, `상태를 ${STATUS_LABEL[c.status]}(으)로 바꿨습니다.`)} />

      <div className="detail-grid">
        <Section title="기본 정보">
          <dl className="kv">
            <Kv k="사번" v={card.employee_no} />
            <Kv k="회사 이메일" v={card.email} />
            <Kv k="전화번호" v={card.phone} />
            <Kv k="성별" v={card.gender} />
            <Kv k="고용 형태" v={EMPLOYMENT_TYPE_LABEL[card.employment_type]} />
            <Kv k="메모" v={card.memo ? <span className="pre">{card.memo}</span> : null} />
          </dl>
        </Section>

        <Section title="재직 정보">
          {card.status === "employed" && <AssignmentForm card={card} departments={departments} onChanged={(c) => changed(c, "부서·보직을 바꿨습니다.")} />}
          <table className="table compact">
            <thead><tr><th>입사일</th><th>퇴사일</th><th>퇴사 사유</th><th>메모</th></tr></thead>
            <tbody>
              {card.employments.map((e) => (
                <tr key={e.id}>
                  <td>{e.hired_on}</td>
                  <td>{e.left_on ?? "재직 중"}</td>
                  <td>{e.exit_reason ? EXIT_REASON_LABEL[e.exit_reason] : ""}</td>
                  <td className="wrap">{e.exit_memo ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <details className="small">
            <summary>부서·보직 이력 {card.assignments.length}건</summary>
            <ul>
              {card.assignments.map((a, i) => (
                <li key={i}>{a.effective_on} {a.department} / {a.position} <span className="muted">({a.changed_by ?? ""} · {fmtDateTime(a.changed_at)})</span></li>
              ))}
            </ul>
          </details>
        </Section>

        <Section title="입사 전 학력">
          {card.educations.length === 0 ? <Empty /> : (
            <ul className="plain">
              {card.educations.map((e, i) => (
                <li key={i}><strong>{e.school}</strong> {e.major ?? ""} <span className="muted">{e.graduated_ym ? `${e.graduated_ym} 졸업` : ""}</span></li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="입사 전 경력">
          {card.careers.length === 0 ? <Empty /> : (
            <ul className="plain">
              {card.careers.map((c, i) => (
                <li key={i}><strong>{c.company}</strong> {c.position ?? ""} <span className="muted">{ymRange(c.start_ym, c.end_ym)}</span></li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      <div className="row-item amounts-toggle">
        <h3>히스토리</h3>
        <button className="secondary small" aria-pressed={amounts} onClick={() => setAmounts(!amounts)}>
          {amounts ? "금액 숨기기" : "연봉·보너스 금액 보기"}
        </button>
        <span className="muted small">금액을 펼치면 열람 기록이 남습니다.</span>
      </div>
      <HistoryPanel cardId={card.id} reloadKey={reloadKey} amounts={amounts} onChanged={refresh} />

      <h3>연도별 요약</h3>
      <YearlySummary cardId={card.id} reloadKey={reloadKey} amounts={amounts} />

      <h3>연도별 평가</h3>
      <EvaluationsPanel cardId={card.id} reloadKey={reloadKey} onChanged={refresh} />

      <h3>연봉·보너스</h3>
      <CompensationPanel cardId={card.id} years={evalYears(card.employments)} reloadKey={reloadKey} onChanged={refresh} shown={amounts} onShow={setAmounts} />

      <h3>상담 기록</h3>
      <CounselsPanel cardId={card.id} years={evalYears(card.employments)} reloadKey={reloadKey} onChanged={refresh} />

      <h3>입사 서류 <span className="muted small">(이력서·자기소개서·포트폴리오·면접평가)</span></h3>
      <FilesPanel cardId={card.id} category="onboarding" employments={card.employments} onChanged={refresh} />

      <h3>첨부파일 <span className="muted small">(근로계약서 등)</span></h3>
      <FilesPanel cardId={card.id} category="attachment" onChanged={refresh} />

      {showDelete && <DeleteDialog card={card} onClose={() => setShowDelete(false)} />}
    </section>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="section">
      <h3>{title}</h3>
      {children}
    </div>
  );
}

function Kv({ k, v }: { k: string; v: ReactNode }) {
  return (
    <>
      <dt>{k}</dt>
      <dd>{v || <span className="muted">-</span>}</dd>
    </>
  );
}

const Empty = () => <p className="muted">-</p>;

function AssignmentForm({ card, departments, onChanged }: { card: Card; departments: Department[]; onChanged: (c: Card) => void }) {
  const [open, setOpen] = useState(false);
  const [dep, setDep] = useState(card.department);
  const [pos, setPos] = useState(card.position);
  const [on, setOn] = useState(todayStr());
  const [error, setError] = useState("");
  if (!open)
    return (
      <p>
        {card.department} / {card.position} <button className="link small" onClick={() => setOpen(true)}>부서·보직 변경</button>
      </p>
    );
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      onChanged(await api<Card>("POST", `/api/cards/${card.id}/assignment`, { department: dep, position: pos, effective_on: on }));
      setOpen(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "바꾸지 못했습니다.");
    }
  };
  return (
    <form className="row-item wrap" onSubmit={submit}>
      <select aria-label="부서" value={dep} onChange={(e) => setDep(e.target.value)} required>
        {departmentOptions(departments, card.department).map((d) => <option key={d} value={d}>{d}</option>)}
      </select>
      <input aria-label="보직" value={pos} onChange={(e) => setPos(e.target.value)} required />
      <input aria-label="변경일" type="date" value={on} onChange={(e) => setOn(e.target.value)} required />
      <button>저장</button>
      <button type="button" className="secondary" onClick={() => setOpen(false)}>취소</button>
      {error && <span className="error">{error}</span>}
    </form>
  );
}

/** 수동 파기: 카드 이름을 직접 입력해야 한다. 복구 불가. 보존 기간 안에는 막힌다(spec 2장). */
function DeleteDialog({ card, onClose }: { card: Card; onClose: () => void }) {
  const [typed, setTyped] = useState("");
  const [error, setError] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api("POST", `/api/cards/${card.id}/delete`, { confirm_name: typed });
      navigate("/cards");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "삭제하지 못했습니다.");
    }
  };
  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="카드 삭제">
      <form className="modal" onSubmit={submit}>
        <h3>인사카드 삭제</h3>
        {!card.deletable ? (
          <p className="notice">{card.delete_blocked_reason}</p>
        ) : (
          <>
            <p>삭제하면 카드 내용과 모든 첨부파일이 지워지며 <strong>복구할 수 없습니다.</strong> 파기 기록(카드 번호·일시·사유·실행자)만 남습니다.</p>
            <label className="field">
              <span>확인을 위해 이름 <strong>{card.name}</strong> 을(를) 입력하세요.</span>
              <input aria-label="확인용 이름" value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus />
            </label>
          </>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="form-actions">
          {card.deletable && <button disabled={typed.trim() !== card.name}>영구 삭제</button>}
          <button type="button" className="secondary" onClick={onClose}>닫기</button>
        </div>
      </form>
    </div>
  );
}
