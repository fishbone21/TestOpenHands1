import { FormEvent, useEffect, useState } from "react";
import { api, ApiError, PublicConfig } from "../api";
import { passwordPolicyError } from "../password";
import { navigate } from "../router";
import { PublicFrame } from "./PublicFrame";

/** 초대 수락(mode=invite)과 비밀번호 재설정(mode=reset) 공용 화면 */
export function SetPasswordPage({ config, mode, token }: { config: PublicConfig; mode: "invite" | "reset"; token: string }) {
  const infoUrl = mode === "invite" ? `/api/auth/invite/${encodeURIComponent(token)}` : `/api/auth/password-reset/${encodeURIComponent(token)}`;
  const submitUrl = mode === "invite" ? "/api/auth/invite/accept" : "/api/auth/password-reset/confirm";
  const [info, setInfo] = useState<{ name: string; email: string } | null>(null);
  const [loadError, setLoadError] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  useEffect(() => {
    api<{ name: string; email: string }>("GET", infoUrl)
      .then(setInfo)
      .catch((e) => setLoadError(e instanceof ApiError ? e.message : "링크를 확인하지 못했습니다."));
  }, [infoUrl]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const policy = passwordPolicyError(pw);
    if (policy) return setError(policy);
    if (pw !== pw2) return setError("비밀번호 확인이 일치하지 않습니다.");
    setError("");
    try {
      await api("POST", submitUrl, { token, password: pw });
      setDone(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "처리하지 못했습니다.");
    }
  };

  const title = mode === "invite" ? "계정 초대 — 비밀번호 설정" : "비밀번호 재설정";
  const goLogin = () => navigate("/login", true);

  return (
    <PublicFrame config={config} title={title}>
      {loadError && (
        <>
          <p className="error" role="alert">{loadError}</p>
          <button className="secondary" onClick={goLogin}>로그인 화면으로</button>
        </>
      )}
      {done && (
        <>
          <p className="notice">비밀번호를 설정했습니다. 새 비밀번호로 로그인하세요.</p>
          <button onClick={goLogin}>로그인하기</button>
        </>
      )}
      {info && !done && (
        <form onSubmit={submit} className="stack">
          <p className="muted">
            {info.name} ({info.email})
          </p>
          {error && <p className="error" role="alert">{error}</p>}
          <label>
            새 비밀번호
            <input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} required autoFocus />
          </label>
          <label>
            새 비밀번호 확인
            <input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required />
          </label>
          <p className="muted small">10자 이상, 영문·숫자·특수문자를 모두 포함하세요.</p>
          <button>비밀번호 설정</button>
        </form>
      )}
    </PublicFrame>
  );
}
