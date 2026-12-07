import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { api, ApiError, Card, FolderTree } from "../api";
import { EvaluationsPanel } from "../cards/EvaluationsPanel";
import { EXIT_REASON_LABEL, fmtDateTime, folderOptions, STATUS_LABEL, ymRange } from "../cards/labels";
import { StatusPanel } from "../cards/StatusPanel";
import { Timeline } from "../cards/Timeline";
import { navigate } from "../router";

/** 카드 상세: 정보, 상태 전환, 재직 정보, 평가, 이벤트 타임라인, 삭제 */
export function CardDetailPage({ cardId }: { cardId: number }) {
  const [card, setCard] = useState<Card | null>(null);
  const [tree, setTree] = useState<FolderTree | null>(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [showDelete, setShowDelete] = useState(false);

  const load = useCallback(() => api<Card>("GET", `/api/cards/${cardId}`).then(setCard), [cardId]);
  useEffect(() => {
    load().catch((e) => setError(e instanceof ApiError && e.status === 404 ? "카드를 찾을 수 없습니다." : "카드를 불러오지 못했습니다."));
    api<FolderTree>("GET", "/api/folders").then(setTree).catch(() => undefined);
  }, [load]);

  const changed = (c: Card, m: string) => {
    setCard(c);
    setMsg(m);
    setError("");
    setReloadKey((k) => k + 1); // 타임라인·평가 새로고침(시스템 이벤트 반영)
  };

  const move = async (folderId: string) => {
    try {
      const c = await api<Card>("POST", `/api/cards/${cardId}/move`, { folder_id: folderId ? Number(folderId) : null });
      changed(c, "폴더를 옮겼습니다.");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "폴더를 옮기지 못했습니다.");
    }
  };

  if (!card) return <section>{error ? <p className="error">{error}</p> : <p className="muted">불러오는 중…</p>}</section>;

  return (
    <section className="card-detail">
      <div className="detail-head">
        <button className="link small" onClick={() => navigate("/cards")}>← 목록</button>
        <h2>
          {card.name} <span className={`badge st-${card.status}`}>{STATUS_LABEL[card.status]}</span>
        </h2>
        <div className="actions">
          <label className="inline muted">폴더
            <select aria-label="폴더 이동" value={card.folder_id ?? ""} onChange={(e) => move(e.target.value)}>
              <option value="">미분류</option>
              {tree && folderOptions(tree.folders).map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </select>
          </label>
          <button className="secondary" onClick={() => navigate(`/cards/${card.id}/edit`)}>정보 수정</button>
          <button className="secondary" onClick={() => setShowDelete(true)}>삭제</button>
        </div>
      </div>
      {msg && <p className="notice" role="status">{msg}</p>}
      {error && <p className="error" role="alert">{error}</p>}

      <StatusPanel key={card.status} card={card} onChanged={(c) => changed(c, `상태를 ${STATUS_LABEL[c.status]}(으)로 바꿨습니다.`)} />
      {card.status === "on_hold" && (
        <p className="notice">보류 사유: {card.hold_reason} · 재검토일 {card.hold_review_on}</p>
      )}

      <div className="detail-grid">
        <Section title="기본 정보">
          <dl className="kv">
            <Kv k="이메일" v={card.email} />
            <Kv k="전화번호" v={card.phone} />
            <Kv k="지원 경로" v={card.apply_channel} />
            <Kv k="지원일" v={card.applied_on} />
            <Kv k="지원 포지션" v={card.folder ?? "미분류"} />
            <Kv k="성별" v={card.gender} />
            <Kv k="GitHub" v={card.github_url ? <a href={card.github_url} target="_blank" rel="noopener noreferrer">{card.github_url}</a> : null} />
            <Kv k="카드 생성" v={fmtDateTime(card.created_at)} />
          </dl>
        </Section>

        {(card.status === "employed" || card.employments.length > 0) && (
          <Section title="재직 정보">
            {card.status === "employed" && <AssignmentForm card={card} onChanged={(c) => changed(c, "부서·보직을 바꿨습니다.")} />}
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
            {card.assignments.length > 0 && (
              <details className="small">
                <summary>부서·보직 이력 {card.assignments.length}건</summary>
                <ul>{card.assignments.map((a, i) => <li key={i}>{fmtDateTime(a.changed_at)} {a.department} / {a.position} <span className="muted">({a.changed_by ?? ""})</span></li>)}</ul>
              </details>
            )}
          </Section>
        )}

        <Section title="학력">
          {card.educations.length === 0 ? <Empty /> : (
            <ul className="plain">
              {card.educations.map((e, i) => (
                <li key={i}><strong>{e.school}</strong> {e.major ?? ""} {e.gpa ? `· ${e.gpa}${e.gpa_max ? `/${e.gpa_max}` : ""}` : ""} <span className="muted">{ymRange(e.start_ym, e.graduated_ym)}{e.graduated_ym ? " 졸업" : ""}</span></li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="경력 (최신순)">
          {card.careers.length === 0 ? <Empty /> : (
            <ul className="plain">
              {card.careers.map((c, i) => (
                <li key={i}>
                  <strong>{c.company}</strong> {c.position ?? ""} {c.is_parttime && <span className="tag">아르바이트</span>}{" "}
                  <span className="muted">{ymRange(c.start_ym, c.end_ym, c.is_current)}</span>
                  {c.duties && <div className="small">{c.duties}</div>}
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="기타 이력">
          {card.activities.length === 0 ? <Empty /> : (
            <ul className="plain">
              {card.activities.map((a, i) => (
                <li key={i}><span className="tag">{a.kind === "training" ? "교육기관" : "특별활동"}</span> {a.name} <span className="muted">{ymRange(a.start_ym, a.end_ym)}</span>{a.description && <div className="small">{a.description}</div>}</li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="공백 기간">
          {card.gap.override ? (
            <p>{card.gap.override} <span className="muted small">(관리자 수정)</span></p>
          ) : card.gap.gaps.length === 0 ? (
            <p className="muted">3개월 이상 공백 없음</p>
          ) : (
            <ul className="plain">{card.gap.gaps.map((g, i) => <li key={i}>{g.start_ym} ~ {g.end_ym} ({g.months}개월)</li>)}</ul>
          )}
          {card.gap.unclear.length > 0 && <p className="muted small">기간 불명확(계산 제외): {card.gap.unclear.join(", ")}</p>}
          <p className="muted small">자동 계산은 참고용입니다. 기준월 {card.gap.reference_ym}(지원일).</p>
        </Section>

        <Section title="주요 프로젝트">
          {card.projects.length === 0 ? <Empty /> : (
            <ul className="plain">{card.projects.map((p, i) => <li key={i}><strong>{p.name}</strong>{p.summary && ` — ${p.summary}`}</li>)}</ul>
          )}
        </Section>
      </div>

      {(card.status === "employed" || card.status === "left") && (
        <>
          <h3>연도별 평가 <span className="muted small">(관리자만 볼 수 있음)</span></h3>
          <EvaluationsPanel cardId={card.id} reloadKey={reloadKey} />
        </>
      )}

      <h3>이벤트 타임라인</h3>
      <Timeline cardId={card.id} reloadKey={reloadKey} />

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

function AssignmentForm({ card, onChanged }: { card: Card; onChanged: (c: Card) => void }) {
  const [open, setOpen] = useState(false);
  const [dep, setDep] = useState(card.department ?? "");
  const [pos, setPos] = useState(card.position ?? "");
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
      onChanged(await api<Card>("POST", `/api/cards/${card.id}/assignment`, { department: dep, position: pos }));
      setOpen(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "바꾸지 못했습니다.");
    }
  };
  return (
    <form className="row-item" onSubmit={submit}>
      <input aria-label="부서" value={dep} onChange={(e) => setDep(e.target.value)} required />
      <input aria-label="보직" value={pos} onChange={(e) => setPos(e.target.value)} required />
      <button>저장</button>
      <button type="button" className="secondary" onClick={() => setOpen(false)}>취소</button>
      {error && <span className="error">{error}</span>}
    </form>
  );
}

/** 수동 삭제: 카드 이름을 직접 입력해야 한다. 복구 불가. */
function DeleteDialog({ card, onClose }: { card: Card; onClose: () => void }) {
  const [typed, setTyped] = useState("");
  const [reason, setReason] = useState<"manual" | "applicant_request">("manual");
  const [error, setError] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api("POST", `/api/cards/${card.id}/delete`, { confirm_name: typed, reason });
      navigate("/cards");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "삭제하지 못했습니다.");
    }
  };
  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="카드 삭제">
      <form className="modal" onSubmit={submit}>
        <h3>인사카드 삭제</h3>
        <p>삭제하면 카드 내용과 타임라인·평가가 모두 지워지며 <strong>복구할 수 없습니다.</strong> 파기 기록(카드 번호·일시·사유·실행자)만 남습니다.</p>
        <label className="field">
          <span>사유</span>
          <select value={reason} onChange={(e) => setReason(e.target.value as typeof reason)}>
            <option value="manual">관리자 수동 삭제</option>
            <option value="applicant_request">지원자 서류 반환·삭제 요청</option>
          </select>
        </label>
        <label className="field">
          <span>확인을 위해 카드 이름 <strong>{card.name}</strong> 을(를) 입력하세요.</span>
          <input aria-label="확인용 이름" value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="form-actions">
          <button disabled={typed.trim() !== card.name}>영구 삭제</button>
          <button type="button" className="secondary" onClick={onClose}>취소</button>
        </div>
      </form>
    </div>
  );
}
