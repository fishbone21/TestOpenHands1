import { FormEvent, useState } from "react";
import { TotpSetup as Setup } from "../api";

/** OTP 앱 등록: QR 코드 + 수동 입력 키 + 6자리 확인 코드 */
export function TotpSetupForm({ setup, onConfirm }: { setup: Setup; onConfirm: (code: string) => Promise<void> }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await onConfirm(code);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="stack">
      <p className="muted">
        Google Authenticator, Microsoft Authenticator 같은 OTP 앱으로 아래 QR 코드를 스캔한 뒤, 앱에 표시된 6자리 숫자를 입력하세요.
      </p>
      <img className="qr" src={setup.qr_svg} alt="OTP 등록 QR 코드" />
      <p className="muted small">
        QR을 쓸 수 없으면 직접 입력: <code>{setup.secret}</code>
      </p>
      <label>
        OTP 코드
        <input
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          value={code}
          onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
          autoFocus
          required
        />
      </label>
      <button disabled={busy || code.length !== 6}>등록 완료</button>
    </form>
  );
}
