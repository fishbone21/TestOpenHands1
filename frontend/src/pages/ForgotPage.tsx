import { FormEvent, useState } from "react";
import { api, ApiError, PublicConfig } from "../api";
import { navigate } from "../router";
import { PublicFrame } from "./PublicFrame";

export function ForgotPage({ config }: { config: PublicConfig }) {
  const [email, setEmail] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      const r = await api<{ detail: string }>("POST", "/api/auth/password-reset/request", { email });
      setMsg(r.detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "처리하지 못했습니다.");
    }
  };
  return (
    <PublicFrame config={config} title="비밀번호 재설정">
      {msg ? (
        <p className="notice">{msg}</p>
      ) : (
        <form onSubmit={submit} className="stack">
          {error && <p className="error">{error}</p>}
          <label>
            가입한 이메일
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
          </label>
          <button>재설정 메일 받기</button>
        </form>
      )}
      <a href="/login" className="small" onClick={(e) => { e.preventDefault(); navigate("/login"); }}>
        로그인 화면으로
      </a>
    </PublicFrame>
  );
}
