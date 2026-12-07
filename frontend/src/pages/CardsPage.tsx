import { useCallback, useEffect, useState } from "react";
import { api, ApiError, CardList, CardStatus, FolderTree, Me } from "../api";
import { IconFolder } from "../components/Icons";
import { folderOptions, STATUS_LABEL, STATUS_ORDER } from "../cards/labels";
import { navigate } from "../router";

type Sort = "name" | "status" | "folder" | "school" | "recent_company" | "date";
type FolderSel = { kind: "all" } | { kind: "unfiled" } | { kind: "folder"; id: number };

const COLUMNS: { key: Sort; label: string }[] = [
  { key: "name", label: "이름" },
  { key: "status", label: "상태" },
  { key: "folder", label: "폴더" },
  { key: "school", label: "학교" },
  { key: "recent_company", label: "최근 회사" },
  { key: "date", label: "지원일(입사일)" },
];

/** 인사카드 보기: 왼쪽 폴더 트리 + 오른쪽 목록(정렬·필터·검색·페이지) */
export function CardsPage({ me }: { me: Me }) {
  const isAdmin = me.role === "admin";
  const [tree, setTree] = useState<FolderTree>({ folders: [], total: 0, unfiled: 0 });
  const [sel, setSel] = useState<FolderSel>({ kind: "all" });
  const [q, setQ] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [status, setStatus] = useState<CardStatus | "">("");
  const [sort, setSort] = useState<Sort>("date");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [list, setList] = useState<CardList | null>(null);
  const [error, setError] = useState("");

  // 입력하는 즉시 검색(짧은 지연으로 요청 수만 줄인다)
  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQ(q), 200);
    return () => window.clearTimeout(t);
  }, [q]);
  useEffect(() => setPage(1), [debouncedQ, status, sel, sort, order]);

  const loadTree = useCallback(() => api<FolderTree>("GET", "/api/folders").then(setTree), []);
  useEffect(() => {
    loadTree().catch(() => setError("폴더를 불러오지 못했습니다."));
  }, [loadTree]);

  useEffect(() => {
    const p = new URLSearchParams({ sort, order, page: String(page) });
    if (debouncedQ.trim()) p.set("q", debouncedQ.trim());
    if (status) p.set("status", status);
    if (sel.kind === "unfiled") p.set("unfiled", "true");
    if (sel.kind === "folder") p.set("folder_id", String(sel.id));
    let alive = true;
    api<CardList>("GET", `/api/cards?${p}`)
      .then((r) => alive && setList(r))
      .catch(() => alive && setError("목록을 불러오지 못했습니다."));
    return () => {
      alive = false;
    };
  }, [debouncedQ, status, sel, sort, order, page]);

  const clickSort = (key: Sort) => {
    if (sort === key) setOrder(order === "asc" ? "desc" : "asc");
    else {
      setSort(key);
      setOrder(key === "date" ? "desc" : "asc");
    }
  };

  const folderAction = async (fn: () => Promise<unknown>) => {
    setError("");
    try {
      await fn();
      await loadTree();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했습니다.");
    }
  };
  const addFolder = (parent_id: number | null) => {
    const name = window.prompt(parent_id ? "하위 폴더 이름" : "새 폴더 이름");
    if (name?.trim()) folderAction(() => api("POST", "/api/folders", { name, parent_id }));
  };
  const renameFolder = (id: number, current: string) => {
    const name = window.prompt("폴더 이름 변경", current);
    if (name?.trim() && name !== current) folderAction(() => api("PATCH", `/api/folders/${id}`, { name }));
  };
  const deleteFolder = (id: number, name: string) => {
    if (!window.confirm(`'${name}' 폴더를 삭제할까요? 카드나 하위 폴더가 있으면 삭제할 수 없습니다.`)) return;
    folderAction(async () => {
      await api("DELETE", `/api/folders/${id}`);
      if (sel.kind === "folder" && sel.id === id) setSel({ kind: "all" });
    });
  };

  const isSel = (s: FolderSel) =>
    s.kind === sel.kind && (s.kind !== "folder" || (sel.kind === "folder" && sel.id === s.id));
  const pages = list ? Math.max(1, Math.ceil(list.total / list.page_size)) : 1;

  return (
    <section className="cards-layout">
      <aside className="folder-tree" aria-label="폴더">
        <div className="folder-head">
          <strong>폴더</strong>
          {isAdmin && <button className="link small" onClick={() => addFolder(null)}>+ 새 폴더</button>}
        </div>
        <ul>
          <li className={isSel({ kind: "all" }) ? "sel" : ""}>
            <button className="tree-item" onClick={() => setSel({ kind: "all" })}>전체 <span className="muted">{tree.total}</span></button>
          </li>
          {folderOptions(tree.folders).map(({ folder: f, depth }) => (
            <li key={f.id} className={`${isSel({ kind: "folder", id: f.id }) ? "sel" : ""} depth-${depth}`}>
              <button className="tree-item" onClick={() => setSel({ kind: "folder", id: f.id })}>
                <IconFolder size={15} /> {f.name}{" "}
                <span className="muted">
                  {/* 상위 폴더는 하위 폴더 카드까지 합쳐 센다(목록도 함께 보여준다) */}
                  {f.card_count + (depth === 0 ? tree.folders.filter((c) => c.parent_id === f.id).reduce((n, c) => n + c.card_count, 0) : 0)}
                </span>
              </button>
              {isAdmin && (
                <span className="tree-actions">
                  {depth === 0 && <button className="link small" title="하위 폴더 추가" onClick={() => addFolder(f.id)}>+</button>}
                  <button className="link small" onClick={() => renameFolder(f.id, f.name)}>이름</button>
                  <button className="link small" onClick={() => deleteFolder(f.id, f.name)}>삭제</button>
                </span>
              )}
            </li>
          ))}
          <li className={isSel({ kind: "unfiled" }) ? "sel" : ""}>
            <button className="tree-item" onClick={() => setSel({ kind: "unfiled" })}>미분류 <span className="muted">{tree.unfiled}</span></button>
          </li>
        </ul>
      </aside>

      <div className="cards-main">
        <div className="toolbar">
          <h2>인사카드 보기</h2>
          <input
            type="search"
            placeholder="이름, 학교, 회사, 프로젝트 검색"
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
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {!isAdmin && (
          <p className="notice">열람 권한을 받은 카드만 보입니다. (카드별 열람 권한 기능은 다음 단계에서 제공됩니다.)</p>
        )}

        <table className="table clickable">
          <thead>
            <tr>
              {COLUMNS.map((c) => (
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
                <td><span className={`badge st-${c.status}`}>{STATUS_LABEL[c.status]}</span></td>
                <td>{c.folder ?? <span className="muted">미분류</span>}</td>
                <td>{c.school ?? ""}</td>
                <td>{c.recent_company ?? ""}</td>
                <td>{c.date ?? ""}{c.date && c.date_kind === "hired" && <span className="muted small"> (입사)</span>}</td>
              </tr>
            ))}
            {list && list.items.length === 0 && (
              <tr><td colSpan={6} className="muted empty">표시할 카드가 없습니다.</td></tr>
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
      </div>
    </section>
  );
}
