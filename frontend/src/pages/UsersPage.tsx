import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, MailResult, Me, UserRow } from "../api";

const STATUS: Record<UserRow["status"], string> = { invited: "초대 대기", active: "활성", disabled: "비활성" };
const ROLE: Record<UserRow["role"], string> = { admin: "관리자", user: "사용자" };

function fmt(d: string | null) {
  return d ? new Date(d).toLocaleString("ko-KR", { dateStyle: "short", timeStyle: "short" }) : "-";
}

/** 설정 > 사용자: 목록, 초대, 역할 변경, 비활성화, 재설정 링크 발송 */
export function UsersPage({ me, onSelfChanged }: { me: Me; onSelfChanged: () => void }) {
  const [users, setUsers] = useState<UserRow[]>([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [link, setLink] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<"user" | "admin">("user");

  const load = useCallback(() => api<UserRow[]>("GET", "/api/admin/users").then(setUsers), []);
  useEffect(() => {
    load().catch(() => setError("사용자 목록을 불러오지 못했습니다."));
  }, [load]);

  const run = async (fn: () => Promise<string | void>, affectsSelf = false) => {
    setMsg("");
    setError("");
    setLink("");
    try {
      const m = await fn();
      if (m) setMsg(m);
      if (affectsSelf) return onSelfChanged();
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했습니다.");
    }
  };

  const mailResult = (r: MailResult, okMsg: string) => {
    if (r.mail_sent) return okMsg;
    setLink(r.link || "");
    return "메일 발송에 실패했습니다. 아래 링크를 직접 전달하세요(SMTP 설정 확인 필요).";
  };

  const invite = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const r = await api<MailResult>("POST", "/api/admin/users", { name, email, role });
      setName("");
      setEmail("");
      setRole("user");
      return mailResult(r, `${r.user.email} 에게 초대 메일을 보냈습니다. 링크는 72시간 동안 유효합니다.`);
    });
  };

  const changeRole = (u: UserRow) => {
    const next = u.role === "admin" ? "user" : "admin";
    const self = u.id === me.id;
    const q = next === "admin"
      ? `${u.name} 님을 관리자로 바꿀까요? 전체 관리자에게 알림 메일이 갑니다.`
      : `${u.name} 님을 사용자로 강등할까요?${self ? " 본인 계정이므로 바로 로그아웃됩니다." : ""}`;
    if (!window.confirm(q)) return;
    run(async () => {
      await api("PATCH", `/api/admin/users/${u.id}/role`, { role: next });
      return `${u.name} 님의 역할을 ${ROLE[next]}(으)로 바꿨습니다.`;
    }, self);
  };

  const disable = (u: UserRow) => {
    const self = u.id === me.id;
    if (!window.confirm(`${u.name} 님을 비활성화할까요? 모든 접근이 즉시 막히며, 기록 보존을 위해 계정은 남습니다.${self ? " 본인 계정이므로 바로 로그아웃됩니다." : ""}`)) return;
    run(async () => {
      await api("POST", `/api/admin/users/${u.id}/disable`);
      return `${u.name} 님을 비활성화했습니다.`;
    }, self);
  };

  const enable = (u: UserRow) =>
    run(async () => {
      await api("POST", `/api/admin/users/${u.id}/enable`);
      return `${u.name} 님을 다시 활성화했습니다.`;
    });

  const resend = (u: UserRow) =>
    run(async () => mailResult(await api<MailResult>("POST", `/api/admin/users/${u.id}/resend-invite`), `${u.email} 에게 초대 메일을 다시 보냈습니다.`));

  const sendReset = (u: UserRow) =>
    run(async () => mailResult(await api<MailResult>("POST", `/api/admin/users/${u.id}/send-reset`), `${u.email} 에게 비밀번호 재설정 링크를 보냈습니다.`));

  const resetTotp = (u: UserRow) => {
    if (!window.confirm(`${u.name} 님의 OTP 등록을 초기화할까요? 다음 로그인 때 다시 등록해야 합니다.`)) return;
    run(async () => {
      await api("POST", `/api/admin/users/${u.id}/reset-totp`);
      return `${u.name} 님의 OTP 등록을 초기화했습니다.`;
    }, u.id === me.id);
  };

  return (
    <section>
      <h2>설정 · 사용자</h2>

      <form className="inline-form" onSubmit={invite} aria-label="사용자 초대">
        <input placeholder="이름" value={name} onChange={(e) => setName(e.target.value)} required />
        <input placeholder="이메일" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <select value={role} onChange={(e) => setRole(e.target.value as "user" | "admin")} aria-label="역할">
          <option value="user">사용자</option>
          <option value="admin">관리자</option>
        </select>
        <button>초대 메일 보내기</button>
      </form>

      {msg && <p className="notice" role="status">{msg}</p>}
      {link && <p className="linkbox"><code>{link}</code></p>}
      {error && <p className="error" role="alert">{error}</p>}

      <table className="table">
        <thead>
          <tr>
            <th>이름</th><th>이메일</th><th>역할</th><th>상태</th><th>2단계 인증</th><th>최근 로그인</th><th>작업</th>
          </tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id} className={u.status === "disabled" ? "dim" : ""}>
              <td>{u.name}{u.id === me.id && " (나)"}</td>
              <td>{u.email}</td>
              <td>{ROLE[u.role]}</td>
              <td>{STATUS[u.status]}{u.locked && " · 잠김"}</td>
              <td>{u.totp_enabled ? "사용" : "-"}</td>
              <td>{fmt(u.last_login_at)}</td>
              <td><div className="actions">
                {u.status !== "disabled" && (
                  <button className="link" onClick={() => changeRole(u)}>{u.role === "admin" ? "사용자로 강등" : "관리자로 변경"}</button>
                )}
                {u.status === "invited" && <button className="link" onClick={() => resend(u)}>초대 재발송</button>}
                {u.status === "active" && <button className="link" onClick={() => sendReset(u)}>재설정 링크</button>}
                {u.totp_enabled && <button className="link" onClick={() => resetTotp(u)}>OTP 초기화</button>}
                {u.status !== "disabled" ? (
                  <button className="link danger" onClick={() => disable(u)}>비활성화</button>
                ) : (
                  <button className="link" onClick={() => enable(u)}>다시 활성화</button>
                )}
              </div></td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">계정은 기록 보존을 위해 삭제하지 않고 비활성화합니다. 마지막 관리자는 강등·비활성화할 수 없습니다.</p>
    </section>
  );
}
