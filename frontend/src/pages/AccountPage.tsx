import { FormEvent, useState } from "react";
import { api, ApiError, Me, TotpSetup } from "../api";
import { TotpSetupForm } from "../components/TotpSetup";
import { passwordPolicyError } from "../password";

export function AccountPage({ me, onChanged }: { me: Me; onChanged: () => void }) {
  const [cur, setCur] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [setup, setSetup] = useState<TotpSetup | null>(null);
  const [disablePw, setDisablePw] = useState("");

  const wrap = async (fn: () => Promise<void>) => {
    setMsg("");
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "처리하지 못했습니다.");
    }
  };

  const changePw = (e: FormEvent) => {
    e.preventDefault();
    const p = passwordPolicyError(pw);
    if (p) return setError(p);
    if (pw !== pw2) return setError("새 비밀번호 확인이 일치하지 않습니다.");
    wrap(async () => {
      await api("POST", "/api/auth/me/password", { current_password: cur, new_password: pw });
      setCur(""); setPw(""); setPw2("");
      setMsg("비밀번호를 바꿨습니다. 다른 기기의 로그인은 해제되었습니다.");
    });
  };

  return (
    <section className="narrow">
      <h2>내 계정</h2>
      <p className="muted">{me.name} · {me.email} · {me.role === "admin" ? "관리자" : "사용자"}</p>
      {msg && <p className="notice" role="status">{msg}</p>}
      {error && <p className="error" role="alert">{error}</p>}

      <h3>비밀번호 변경</h3>
      <form onSubmit={changePw} className="stack">
        <label>현재 비밀번호<input type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required /></label>
        <label>새 비밀번호<input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} required /></label>
        <label>새 비밀번호 확인<input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required /></label>
        <button>비밀번호 변경</button>
      </form>

      <h3>2단계 인증(OTP)</h3>
      {me.totp_enabled ? (
        me.role === "admin" ? (
          <p className="muted">사용 중입니다. 관리자는 2단계 인증이 필수라 끌 수 없습니다.</p>
        ) : (
          <form className="stack" onSubmit={(e) => { e.preventDefault(); wrap(async () => {
            await api("POST", "/api/auth/me/totp/disable", { password: disablePw });
            setDisablePw("");
            onChanged();
          }); }}>
            <p className="muted">사용 중입니다. 끄려면 비밀번호를 입력하세요.</p>
            <label>비밀번호<input type="password" value={disablePw} onChange={(e) => setDisablePw(e.target.value)} required /></label>
            <button className="secondary">2단계 인증 끄기</button>
          </form>
        )
      ) : setup ? (
        <TotpSetupForm setup={setup} onConfirm={(code) => wrap(async () => {
          await api("POST", "/api/auth/me/totp/confirm", { code });
          setSetup(null);
          onChanged();
        })} />
      ) : (
        <>
          <p className="muted">사용자 계정은 선택 사항입니다. 켜면 로그인할 때 OTP 코드를 한 번 더 입력합니다.</p>
          <button onClick={() => wrap(async () => setSetup(await api<TotpSetup>("POST", "/api/auth/me/totp/start")))}>2단계 인증 켜기</button>
        </>
      )}
    </section>
  );
}
