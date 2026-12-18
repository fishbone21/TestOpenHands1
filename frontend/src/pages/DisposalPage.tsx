import { useEffect, useState } from "react";
import { api, ApiError, Disposal } from "../api";
import { fmtDateTime } from "../cards/labels";
import { navigate } from "../router";

/** 설정 > 파기 대상: 퇴사 후 보관 기간이 지난 카드. 파기는 카드 화면의 '삭제'에서 직접 실행한다. */
export function DisposalPage() {
  const [data, setData] = useState<Disposal | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<Disposal>("GET", "/api/disposal").then(setData).catch((e) => setError(e instanceof ApiError ? e.message : "불러오지 못했습니다."));
  }, []);
  const go = (id: number) => navigate(`/cards/${id}`);
  return (
    <section>
      <h2>설정 · 파기 대상</h2>
      <p className="muted small">
        퇴사 후 {data?.retention_years ?? 3}년이 지난 카드입니다. 매월 1일 전체 관리자에게 건수와 링크만 메일로 알립니다.
        파기는 자동으로 하지 않으며, 카드를 열어 '삭제'로 직접 실행합니다(복구 불가).
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      <table className="table">
        <thead><tr><th>이름</th><th>사번</th><th>부서</th><th>퇴사일</th><th>파기 가능일</th><th>경과</th><th></th></tr></thead>
        <tbody>
          {data?.targets.map((t) => (
            <tr key={t.card_id}>
              <td>{t.name}</td>
              <td>{t.employee_no ?? ""}</td>
              <td>{t.department}</td>
              <td>{t.left_on ?? ""}</td>
              <td>{t.due_on}</td>
              <td>{t.overdue_days}일</td>
              <td><button className="link" onClick={() => go(t.card_id)}>카드 열기</button></td>
            </tr>
          ))}
          {data && data.targets.length === 0 && <tr><td colSpan={7} className="muted empty">파기 대상이 없습니다.</td></tr>}
        </tbody>
      </table>

      <h3>파기 기록</h3>
      <p className="muted small">파기한 카드는 번호·일시·사유·실행자만 남습니다.</p>
      <table className="table compact">
        <thead><tr><th>카드 번호</th><th>일시</th><th>사유</th><th>실행자</th></tr></thead>
        <tbody>
          {data?.logs.map((l) => (
            <tr key={l.id}><td>#{l.card_id}</td><td>{fmtDateTime(l.disposed_at)}</td><td>{l.reason}</td><td>{l.actor ?? ""}</td></tr>
          ))}
          {data && data.logs.length === 0 && <tr><td colSpan={4} className="muted empty">기록이 없습니다.</td></tr>}
        </tbody>
      </table>
    </section>
  );
}
