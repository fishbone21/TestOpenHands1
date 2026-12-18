import { useEffect, useState } from "react";
import { AccessRow, api } from "../api";
import { fmtDateTime } from "./labels";
import { navigate } from "../router";

/** 메인 화면(인사카드 목록)의 최근 접속 기록 10줄. 실패·처음 보는 IP·허용 IP 밖 접속은 굵게 표시. */
export function RecentAccess() {
  const [rows, setRows] = useState<AccessRow[] | null>(null);
  useEffect(() => {
    api<AccessRow[]>("GET", "/api/audit-logs/recent-access?limit=10").then(setRows).catch(() => setRows([]));
  }, []);
  if (!rows) return null;
  const note = (r: AccessRow) => [r.disallowed && "허용 IP 밖", r.new_ip && "새 IP"].filter(Boolean).join(" · ");
  return (
    <aside className="recent-access" aria-label="최근 접속 기록">
      <div className="row-item">
        <strong>최근 접속 기록</strong>
        <a className="small" href="/settings/audit?category=access" onClick={(e) => { e.preventDefault(); navigate("/settings/audit?category=access"); }}>전체 보기</a>
      </div>
      <table className="table compact small">
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className={r.highlight ? "strong" : ""}>
              <td>{fmtDateTime(r.at)}</td>
              <td>{r.user_name ?? ""} <span className="muted">{r.user_email ?? ""}</span></td>
              <td>{r.ip ?? ""}</td>
              <td>{r.result}{note(r) && ` (${note(r)})`}</td>
            </tr>
          ))}
          {rows.length === 0 && <tr><td className="muted">기록이 없습니다.</td></tr>}
        </tbody>
      </table>
    </aside>
  );
}
