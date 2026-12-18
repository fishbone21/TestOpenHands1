import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, Department } from "../api";

/** 설정 > 부서 목록. 이름을 바꿔도 지난 부서 이력은 당시 이름 그대로 남는다. */
export function DepartmentsPage() {
  const [list, setList] = useState<Department[]>([]);
  const [name, setName] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => api<Department[]>("GET", "/api/departments").then(setList), []);
  useEffect(() => {
    load().catch(() => setError("부서 목록을 불러오지 못했습니다."));
  }, [load]);

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg("");
    setError("");
    try {
      await fn();
      setMsg(ok);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했습니다.");
    }
  };

  const add = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      await api("POST", "/api/departments", { name });
      setName("");
    }, `${name} 부서를 추가했습니다.`);
  };
  const rename = (d: Department) => {
    const next = window.prompt("새 부서 이름 (지난 이력은 당시 이름 그대로 남습니다)", d.name);
    if (next?.trim() && next !== d.name) run(() => api("PATCH", `/api/departments/${d.id}`, { name: next, active: d.active }), "부서 이름을 바꿨습니다.");
  };
  const toggle = (d: Department) =>
    run(() => api("PATCH", `/api/departments/${d.id}`, { name: d.name, active: !d.active }), d.active ? "사용 안 함으로 바꿨습니다." : "다시 사용합니다.");
  const remove = (d: Department) => {
    if (window.confirm(`'${d.name}' 부서를 삭제할까요?`)) run(() => api("DELETE", `/api/departments/${d.id}`), "삭제했습니다.");
  };
  const move = (i: number, delta: number) => {
    const ids = list.map((d) => d.id);
    const j = i + delta;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    run(() => api("POST", "/api/departments/order", { ids }), "순서를 바꿨습니다.");
  };

  return (
    <section>
      <h2>설정 · 부서 목록</h2>
      <form className="inline-form" onSubmit={add} aria-label="부서 추가">
        <input placeholder="부서 이름" value={name} onChange={(e) => setName(e.target.value)} required maxLength={100} />
        <button>추가</button>
      </form>
      {msg && <p className="notice" role="status">{msg}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <table className="table">
        <thead><tr><th>순서</th><th>부서</th><th>상태</th><th>현재 인원</th><th>작업</th></tr></thead>
        <tbody>
          {list.map((d, i) => (
            <tr key={d.id} className={d.active ? "" : "dim"}>
              <td>
                <button className="link small" aria-label="위로" onClick={() => move(i, -1)}>▲</button>
                <button className="link small" aria-label="아래로" onClick={() => move(i, 1)}>▼</button>
              </td>
              <td>{d.name}</td>
              <td>{d.active ? "사용" : "사용 안 함"}</td>
              <td>{d.card_count}</td>
              <td><div className="actions">
                <button className="link" onClick={() => rename(d)}>이름 변경</button>
                <button className="link" onClick={() => toggle(d)}>{d.active ? "사용 안 함" : "다시 사용"}</button>
                {d.card_count === 0 && <button className="link danger" onClick={() => remove(d)}>삭제</button>}
              </div></td>
            </tr>
          ))}
          {list.length === 0 && <tr><td colSpan={5} className="muted empty">부서가 없습니다. 직원 등록 전에 부서를 추가하세요.</td></tr>}
        </tbody>
      </table>
      <p className="muted small">직원이 있는 부서는 삭제할 수 없습니다. 사용 안 함으로 바꾸면 새로 배정할 수 없습니다.</p>
    </section>
  );
}
