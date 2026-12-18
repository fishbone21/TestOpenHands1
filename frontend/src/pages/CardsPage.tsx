import { useEffect, useState } from "react";
import { api, CardList, CardStatus } from "../api";
import { STATUS_LABEL, STATUS_ORDER, won } from "../cards/labels";
import { RecentAccess } from "../cards/RecentAccess";
import { useDepartments } from "../cards/useDepartments";
import { navigate } from "../router";

type Sort = "name" | "employee_no" | "status" | "department" | "position" | "hired_on" | "latest_grade" | "salary";

const COLUMNS: { key: Sort; label: string }[] = [
  { key: "name", label: "이름" },
  { key: "employee_no", label: "사번" },
  { key: "status", label: "상태" },
  { key: "department", label: "부서" },
  { key: "position", label: "보직" },
  { key: "hired_on", label: "입사일" },
  { key: "latest_grade", label: "최근 등급" },
];

/** 인사카드 보기: 목록(정렬·상태/부서 필터·검색·페이지) */
export function CardsPage({ aside }: { aside?: React.ReactNode }) {
  const departments = useDepartments();
  const [q, setQ] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [status, setStatus] = useState<CardStatus | "">("employed");
  const [dept, setDept] = useState("");
  const [sort, setSort] = useState<Sort>("name");
  const [order, setOrder] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(1);
  // 연봉 열은 기본으로 숨긴다. 켤 때마다 서버가 감사 로그에 남긴다(spec 7장)
  const [showSalary, setShowSalary] = useState(false);
  const [list, setList] = useState<CardList | null>(null);
  const [error, setError] = useState("");

  // 입력하는 즉시 검색(짧은 지연으로 요청 수만 줄인다)
  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQ(q), 200);
    return () => window.clearTimeout(t);
  }, [q]);
  useEffect(() => setPage(1), [debouncedQ, status, dept, sort, order]);
  useEffect(() => {
    if (!showSalary && sort === "salary") setSort("name");
  }, [showSalary, sort]);

  useEffect(() => {
    const p = new URLSearchParams({ sort, order, page: String(page) });
    if (debouncedQ.trim()) p.set("q", debouncedQ.trim());
    if (status) p.set("status", status);
    if (dept) p.set("department", dept);
    if (showSalary) p.set("show_salary", "true");
    let alive = true;
    api<CardList>("GET", `/api/cards?${p}`)
      .then((r) => alive && setList(r))
      .catch(() => alive && setError("목록을 불러오지 못했습니다."));
    return () => {
      alive = false;
    };
  }, [debouncedQ, status, dept, sort, order, page, showSalary]);
  const columns = showSalary ? [...COLUMNS, { key: "salary" as Sort, label: "현재 연봉" }] : COLUMNS;

  const clickSort = (key: Sort) => {
    if (sort === key) setOrder(order === "asc" ? "desc" : "asc");
    else {
      setSort(key);
      setOrder(key === "hired_on" ? "desc" : "asc");
    }
  };
  const pages = list ? Math.max(1, Math.ceil(list.total / list.page_size)) : 1;

  return (
    <section className="cards-main">
      <div className="toolbar">
        <h2>인사카드 보기</h2>
        <input
          type="search"
          placeholder="이름, 사번, 부서 검색"
          aria-label="검색"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          className="search"
        />
        <div className="status-filter" role="group" aria-label="상태 필터">
          <button className={status === "" ? "chip on" : "chip"} onClick={() => setStatus("")}>전체</button>
          {STATUS_ORDER.map((s) => (
            <button key={s} className={status === s ? "chip on" : "chip"} onClick={() => setStatus(s)}>{STATUS_LABEL[s]}</button>
          ))}
        </div>
        <select aria-label="부서 필터" value={dept} onChange={(e) => setDept(e.target.value)}>
          <option value="">전체 부서</option>
          {departments.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)}
        </select>
        <label className="check">
          <input type="checkbox" checked={showSalary} onChange={(e) => setShowSalary(e.target.checked)} /> 연봉 표시
        </label>
      </div>
      {aside}
      {error && <p className="error" role="alert">{error}</p>}

      <table className="table clickable">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} aria-sort={sort === c.key ? (order === "asc" ? "ascending" : "descending") : "none"}>
                <button className="th-sort" onClick={() => clickSort(c.key)}>
                  {c.label} {sort === c.key ? (order === "asc" ? "▲" : "▼") : ""}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {list?.items.map((c) => (
            <tr key={c.id} onClick={() => navigate(`/cards/${c.id}`)}>
              <td><a href={`/cards/${c.id}`} onClick={(e) => e.preventDefault()}>{c.name}</a></td>
              <td>{c.employee_no ?? ""}</td>
              <td><span className={`badge st-${c.status}`}>{STATUS_LABEL[c.status]}</span></td>
              <td>{c.department}</td>
              <td>{c.position}</td>
              <td>{c.hired_on ?? ""}</td>
              <td>{c.latest_grade ? `${c.latest_grade} (${c.latest_grade_year})` : ""}</td>
              {showSalary && <td className="num">{c.salary === null ? "" : won(c.salary)}</td>}
            </tr>
          ))}
          {list && list.items.length === 0 && (
            <tr><td colSpan={columns.length} className="muted empty">표시할 직원이 없습니다.</td></tr>
          )}
        </tbody>
      </table>

      {list && list.total > 0 && (
        <div className="pager">
          <button className="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>이전</button>
          <span>{page} / {pages} 페이지 · 총 {list.total}건</span>
          <button className="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>다음</button>
        </div>
      )}
      <RecentAccess />
    </section>
  );
}
