import { FormEvent, useState } from "react";
import { api, ApiError, PublicConfig, TotpSetup } from "../api";
import { TotpSetupForm } from "../components/TotpSetup";
import { navigate } from "../router";
import { PublicFrame } from "./PublicFrame";

type Step = "password" | "totp" | "totp_setup";

export function LoginPage({ config, notice, onDone }: { config: PublicConfig; notice?: string; onDone: () => void }) {
  const [step, setStep] = useState<Step>("password");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [setup, setSetup] = useState<TotpSetup | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const handleNext = async (next: string) => {
    if (next === "done") return onDone();
    if (next === "totp_setup") {
      setSetup(await api<TotpSetup>("POST", "/api/auth/login/totp-setup/start"));
    }
    setStep(next as Step);
  };

  const run = async (fn: () => Promise<void>) => {
    setError("");
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "서버에 연결하지 못했습니다.");
      if (e instanceof ApiError && e.status === 423) {
        setStep("password");
        setPassword("");
        setCode("");
      }
    } finally {
      setBusy(false);
    }
  };

  const submitPassword = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const r = await api<{ next: string }>("POST", "/api/auth/login", { email, password });
      await handleNext(r.next);
    });
  };

  const submitCode = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const r = await api<{ next: string }>("POST", "/api/auth/login/totp", { code });
      await handleNext(r.next);
    });
  };

  const confirmSetup = (c: string) =>
    run(async () => {
      const r = await api<{ next: string }>("POST", "/api/auth/login/totp-setup/confirm", { code: c });
      await handleNext(r.next);
    });

  const title = step === "password" ? "로그인" : step === "totp" ? "2단계 인증" : "2단계 인증 등록";

  return (
    <PublicFrame config={config} title={title}>
      {notice && step === "password" && <p className="notice">{notice}</p>}
      {error && <p className="error" role="alert">{error}</p>}

      {step === "password" && (
        <form onSubmit={submitPassword} className="stack">
          <label>
            이메일
            <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
          </label>
          <label>
            비밀번호
            <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </label>
          <button disabled={busy}>로그인</button>
          <a href="/forgot" onClick={(e) => { e.preventDefault(); navigate("/forgot"); }} className="small">
            비밀번호를 잊으셨나요?
          </a>
        </form>
      )}

      {step === "totp" && (
        <form onSubmit={submitCode} className="stack">
          <p className="muted">OTP 앱에 표시된 6자리 숫자를 입력하세요.</p>
          <label>
            OTP 코드
            <input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus required />
          </label>
          <button disabled={busy || code.length !== 6}>확인</button>
        </form>
      )}

      {step === "totp_setup" && setup && (
        <>
          <p className="notice">관리자 계정은 2단계 인증이 필수입니다. 처음 한 번만 등록하면 됩니다.</p>
          <TotpSetupForm setup={setup} onConfirm={confirmSetup} />
        </>
      )}
    </PublicFrame>
  );
}
