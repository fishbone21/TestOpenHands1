import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, AuditPage as AuditPageData } from "../api";
import { fmtDateTime } from "../cards/labels";
import { navigate } from "../router";

interface Filters {
  category: string;
  user: string;
  card_id: string;
  ip: string;
  date_from: string;
  date_to: string;
}

const EMPTY: Filters = { category: "", user: "", card_id: "", ip: "", date_from: "", date_to: "" };

function fromLocation(): Filters {
  const q = new URLSearchParams(window.location.search);
  return { ...EMPTY, ...Object.fromEntries(Object.keys(EMPTY).map((k) => [k, q.get(k) ?? ""])) };
}

/** 설정 > 감사 로그: 읽기 전용. 누구도 수정·삭제할 수 없다. */
export function AuditPage() {
  const [filters, setFilters] = useState<Filters>(fromLocation);
  const [applied, setApplied] = useState<Filters>(fromLocation);
  const [page, setPage] = useState(1);
  const [data, setData] = useState<AuditPageData | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const q = new URLSearchParams();
    Object.entries(applied).forEach(([k, v]) => v && q.set(k, v));
    if (page > 1) q.set("page", String(page));
    const qs = q.toString();
    setData(await api<AuditPageData>("GET", `/api/audit-logs${qs ? `?${qs}` : ""}`));
  }, [applied, page]);
  useEffect(() => {
    load().catch((e) => setError(e instanceof ApiError ? e.message : "감사 로그를 불러오지 못했습니다."));
  }, [load]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setPage(1);
    setApplied(filters);
  };
  const set = (k: keyof Filters, v: string) => setFilters({ ...filters, [k]: v });
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <section>
      <h2>설정 · 감사 로그</h2>
      <p className="muted small">
        로그인·조회·수정·삭제·파일 열람·연봉 표시·상담 열람·계정·설정 변경 기록입니다. 금액과 상담 내용은 남기지 않습니다.
        아무도 수정·삭제할 수 없으며 {data?.retention_years ?? 3}년 보관합니다.
      </p>
      <form className="row-item wrap filters" onSubmit={submit} aria-label="감사 로그 필터">
        <select aria-label="분류" value={filters.category} onChange={(e) => set("category", e.target.value)}>
          <option value="">전체 분류</option>
          {Object.entries(data?.categories ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <input aria-label="사용자" placeholder="이름·이메일" value={filters.user} onChange={(e) => set("user", e.target.value)} />
        <input aria-label="카드 번호" placeholder="카드 번호" inputMode="numeric" value={filters.card_id} onChange={(e) => set("card_id", e.target.value.replace(/\D/g, ""))} size={8} />
        <input aria-label="IP" placeholder="IP" value={filters.ip} onChange={(e) => set("ip", e.target.value)} size={14} />
        <input aria-label="시작일" type="date" value={filters.date_from} onChange={(e) => set("date_from", e.target.value)} />
        <input aria-label="종료일" type="date" value={filters.date_to} onChange={(e) => set("date_to", e.target.value)} />
        <button>조회</button>
        <button type="button" className="secondary" onClick={() => { setFilters(EMPTY); setApplied(EMPTY); setPage(1); }}>초기화</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      <table className="table compact">
        <thead>
          <tr><th>일시</th><th>사용자</th><th>분류</th><th>행위</th><th>대상 카드</th><th>대상</th><th>IP</th></tr>
        </thead>
        <tbody>
          {data?.items.map((r) => (
            <tr key={r.id} className={r.action === "login_failure" || r.action === "login_locked" || r.action === "ip_blocked" || r.flags === "new_ip" ? "strong" : ""}>
              <td>{fmtDateTime(r.at)}</td>
              <td>{r.user_name ?? ""} <span className="muted small">{r.user_email ?? ""}</span></td>
              <td>{data.categories[r.category] ?? r.category}</td>
              <td>{r.label}{r.flags === "new_ip" && <span className="tag">새 IP</span>}</td>
              <td>
                {r.card_id && (
                  <a href={`/cards/${r.card_id}`} onClick={(e) => { e.preventDefault(); navigate(`/cards/${r.card_id}`); }}>#{r.card_id}</a>
                )}
              </td>
              <td>{r.target ?? ""}</td>
              <td>{r.ip ?? ""}</td>
            </tr>
          ))}
          {data && data.items.length === 0 && <tr><td colSpan={7} className="muted empty">기록이 없습니다.</td></tr>}
        </tbody>
      </table>
      {data && data.total > data.page_size && (
        <div className="pager">
          <button className="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>이전</button>
          <span>{page} / {pages} (총 {data.total}건)</span>
          <button className="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>다음</button>
        </div>
      )}
    </section>
  );
}
