import { FormEvent, ReactNode, useEffect, useState } from "react";
import { api, ApiError, SystemSettings, SystemSettingsInput } from "../api";

/** 설정 화면 공용: 현재 값을 불러와 일부만 바꿔 저장한다(서버는 전체 값을 받는다). */
function useSystemSettings() {
  const [data, setData] = useState<SystemSettings | null>(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    api<SystemSettings>("GET", "/api/settings/system").then(setData).catch((e) => setError(e instanceof ApiError ? e.message : "설정을 불러오지 못했습니다."));
  }, []);
  const save = async (change: Partial<SystemSettingsInput>) => {
    if (!data) return;
    setError("");
    setMsg("");
    const { smtp_password_set: _p, current_ip: _i, current_ip_allowed: _a, ...rest } = data;
    void _p; void _i; void _a;
    try {
      setData(await api<SystemSettings>("PUT", "/api/settings/system", { ...rest, smtp_password: null, ...change }));
      setMsg("저장했습니다.");
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했습니다.");
      return false;
    }
  };
  return { data, error, msg, save, setMsg, setError };
}

function Frame({ title, note, error, msg, children }: { title: string; note: ReactNode; error: string; msg: string; children: ReactNode }) {
  return (
    <section className="settings-form">
      <h2>설정 · {title}</h2>
      <p className="muted small">{note}</p>
      {msg && <p className="notice" role="status">{msg}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {children}
    </section>
  );
}

/** 설정 > 이메일(SMTP) */
export function MailSettingsPage() {
  const { data, error, msg, save, setMsg, setError } = useSystemSettings();
  const [form, setForm] = useState<{ host: string; port: string; user: string; password: string; from: string; security: "none" | "starttls" | "ssl" } | null>(null);
  useEffect(() => {
    if (data && !form)
      setForm({
        host: data.smtp_host, port: String(data.smtp_port), user: data.smtp_user, password: "", from: data.smtp_from,
        security: data.smtp_ssl ? "ssl" : data.smtp_starttls ? "starttls" : "none",
      });
  }, [data, form]);
  if (!data || !form) return <Frame title="이메일(SMTP)" note="" error={error} msg={msg}><p className="muted">불러오는 중…</p></Frame>;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (await save({
      smtp_host: form.host, smtp_port: Number(form.port), smtp_user: form.user, smtp_from: form.from,
      smtp_password: form.password ? form.password : null,
      smtp_starttls: form.security === "starttls", smtp_ssl: form.security === "ssl",
    }))
      setForm({ ...form, password: "" });
  };
  const testMail = async () => {
    setMsg("");
    setError("");
    try {
      const r = await api<{ ok: boolean; to: string; error: string | null }>("POST", "/api/settings/system/test-mail");
      if (r.ok) setMsg(`${r.to}(으)로 시험 메일을 보냈습니다. 받은편지함을 확인하세요.`);
      else setError(`시험 메일을 보내지 못했습니다: ${r.error ?? ""}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "시험 메일을 보내지 못했습니다.");
    }
  };
  const f = (k: keyof typeof form, v: string) => setForm({ ...form, [k]: v });
  return (
    <Frame title="이메일(SMTP)" note="초대·비밀번호 재설정·계정 변경 알림·파기 대상 알림 메일에 씁니다. 메일 본문에는 이름·금액·평가·상담 내용을 넣지 않습니다." error={error} msg={msg}>
      <form onSubmit={submit} className="form-grid">
        <label className="field"><span>SMTP 서버</span><input aria-label="SMTP 서버" value={form.host} onChange={(e) => f("host", e.target.value)} required /></label>
        <label className="field"><span>포트</span><input aria-label="포트" inputMode="numeric" value={form.port} onChange={(e) => f("port", e.target.value.replace(/\D/g, ""))} required /></label>
        <label className="field"><span>보안 연결</span>
          <select aria-label="보안 연결" value={form.security} onChange={(e) => f("security", e.target.value)}>
            <option value="none">없음</option>
            <option value="starttls">STARTTLS (보통 587)</option>
            <option value="ssl">SSL/TLS (보통 465)</option>
          </select>
        </label>
        <label className="field"><span>계정</span><input aria-label="계정" value={form.user} onChange={(e) => f("user", e.target.value)} autoComplete="off" /></label>
        <label className="field"><span>비밀번호</span>
          <input aria-label="비밀번호" type="password" value={form.password} onChange={(e) => f("password", e.target.value)} autoComplete="new-password"
            placeholder={data.smtp_password_set ? "저장됨 (바꿀 때만 입력)" : "없음"} />
        </label>
        <label className="field"><span>발신 주소</span><input aria-label="발신 주소" value={form.from} onChange={(e) => f("from", e.target.value)} required /></label>
        <div className="form-actions">
          <button>저장</button>
          <button type="button" className="secondary" onClick={testMail}>내 주소로 시험 메일 보내기</button>
        </div>
      </form>
    </Frame>
  );
}

/** 설정 > 경고문·허용 IP(보관 기간 포함) */
export function SecuritySettingsPage() {
  const { data, error, msg, save } = useSystemSettings();
  const [form, setForm] = useState<{ warning: string; footer: string; enabled: boolean; ips: string; leave: string; audit: string } | null>(null);
  useEffect(() => {
    if (data && !form)
      setForm({
        warning: data.login_warning, footer: data.footer_notice, enabled: data.ip_allowlist_enabled, ips: data.ip_allowlist.join("\n"),
        leave: String(data.retention_years_after_leave), audit: String(data.audit_retention_years),
      });
  }, [data, form]);
  if (!data || !form) return <Frame title="경고문·허용 IP" note="" error={error} msg={msg}><p className="muted">불러오는 중…</p></Frame>;

  const ips = form.ips.split(/[\n,]/).map((s) => s.trim()).filter(Boolean);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save({
      login_warning: form.warning, footer_notice: form.footer, ip_allowlist_enabled: form.enabled, ip_allowlist: ips,
      retention_years_after_leave: Number(form.leave), audit_retention_years: Number(form.audit),
    });
  };
  const set = (k: keyof typeof form, v: string | boolean) => setForm({ ...form, [k]: v });
  return (
    <Frame title="경고문·허용 IP" note="사내망·VPN 대역만 허용하세요. 서버 방화벽(firewalld)에서도 같은 대역만 열어 두 겹으로 막습니다(install.txt 6번)." error={error} msg={msg}>
      <form onSubmit={submit}>
        <h3>접속 허용 IP</h3>
        <label className="check">
          <input type="checkbox" checked={form.enabled} onChange={(e) => set("enabled", e.target.checked)} /> 허용 IP 목록 사용(권장)
        </label>
        <label className="field">
          <span>허용 IP·대역 (한 줄에 하나. 예: 192.168.1.0/24, 10.8.0.0/24, 192.168.1.10)</span>
          <textarea aria-label="허용 IP 목록" rows={6} value={form.ips} onChange={(e) => set("ips", e.target.value)} />
        </label>
        <p className="small">
          지금 접속한 IP: <strong>{data.current_ip ?? "알 수 없음"}</strong>{" "}
          {data.current_ip_allowed ? <span className="muted">(목록 안)</span> : <span className="error">(목록 밖: 이 IP를 넣지 않으면 저장할 수 없습니다)</span>}
        </p>

        <h3>문구</h3>
        <label className="field"><span>로그인 화면 경고문</span><textarea aria-label="로그인 화면 경고문" rows={3} value={form.warning} onChange={(e) => set("warning", e.target.value)} required /></label>
        <label className="field"><span>화면 하단 보안 문구</span><input aria-label="화면 하단 보안 문구" value={form.footer} onChange={(e) => set("footer", e.target.value)} required /></label>

        <h3>보관 기간</h3>
        <div className="row-item wrap">
          <label>퇴사 후 보관 <input aria-label="퇴사 후 보관 기간" type="number" min={3} max={20} value={form.leave} onChange={(e) => set("leave", e.target.value)} /> 년</label>
          <label>감사 로그 보관 <input aria-label="감사 로그 보관 기간" type="number" min={1} max={20} value={form.audit} onChange={(e) => set("audit", e.target.value)} /> 년</label>
        </div>
        <p className="muted small">퇴사 후 보관 기간은 근로기준법상 서류 보존 의무(3년)보다 짧게 할 수 없습니다.</p>
        <div className="form-actions"><button>저장</button></div>
      </form>
    </Frame>
  );
}
