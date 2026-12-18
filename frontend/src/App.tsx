import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, Me, PublicConfig, setUnauthorizedHandler } from "./api";
import { MobileGuard } from "./components/MobileGuard";
import { AccountPage } from "./pages/AccountPage";
import { ForgotPage } from "./pages/ForgotPage";
import { LoginPage } from "./pages/LoginPage";
import { SetPasswordPage } from "./pages/SetPasswordPage";
import { CardDetailPage } from "./pages/CardDetailPage";
import { CardFormPage } from "./pages/CardFormPage";
import { CardsPage } from "./pages/CardsPage";
import { DepartmentsPage } from "./pages/DepartmentsPage";
import { GuidelinesPage } from "./pages/GuidelinesPage";
import { SettingsTabs } from "./pages/SettingsTabs";
import { Shell } from "./pages/Shell";
import { AuditPage } from "./pages/AuditPage";
import { DisposalPage } from "./pages/DisposalPage";
import { MailSettingsPage, SecuritySettingsPage } from "./pages/SystemSettingsPages";
import { TrashPage } from "./pages/TrashPage";
import { UsersPage } from "./pages/UsersPage";
import { navigate, usePath } from "./router";

const IDLE_NOTICE = "30분 동안 활동이 없어 자동 로그아웃되었습니다. 다시 로그인하세요.";

function Inner() {
  const path = usePath();
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [me, setMe] = useState<Me | null | undefined>(undefined); // undefined = 확인 중
  const [notice, setNotice] = useState("");
  const [fatal, setFatal] = useState("");
  const lastActivity = useRef(Date.now());

  const loadMe = useCallback(async () => {
    try {
      setMe(await api<Me>("GET", "/api/auth/me"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null);
      else throw e;
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setMe((prev) => {
        if (prev) setNotice("로그인 세션이 만료되었습니다. 다시 로그인하세요.");
        return null;
      });
    });
    api<PublicConfig>("GET", "/api/public/config")
      .then(setConfig)
      .catch((e) => setFatal(e instanceof ApiError ? e.message : "서버에 연결하지 못했습니다. 잠시 후 다시 시도하세요."));
    loadMe().catch(() => setMe(null));
  }, [loadMe]);

  // 프론트엔드 측 자동 로그아웃(서버도 30분 무활동 세션을 끊는다)
  useEffect(() => {
    if (!me || !config) return;
    const bump = () => (lastActivity.current = Date.now());
    const events = ["mousemove", "mousedown", "keydown", "scroll", "touchstart"];
    events.forEach((ev) => window.addEventListener(ev, bump, { passive: true }));
    const timer = window.setInterval(async () => {
      if (Date.now() - lastActivity.current > config.session_idle_minutes * 60_000) {
        await api("POST", "/api/auth/logout").catch(() => undefined);
        setNotice(IDLE_NOTICE);
        setMe(null);
      }
    }, 15_000);
    return () => {
      events.forEach((ev) => window.removeEventListener(ev, bump));
      window.clearInterval(timer);
    };
  }, [me, config]);

  const isPublic = path === "/login" || path === "/forgot" || path.startsWith("/invite/") || path.startsWith("/reset/");

  useEffect(() => {
    if (me === null && !isPublic) navigate("/login", true);
    if (me && (path === "/login" || path === "/")) navigate("/cards", true);
  }, [me, isPublic, path]);

  if (fatal) return <div className="loading" role="alert">{fatal}</div>;
  if (!config || me === undefined) return <div className="loading">불러오는 중…</div>;

  if (path.startsWith("/invite/")) return <SetPasswordPage config={config} mode="invite" token={path.slice(8)} />;
  if (path.startsWith("/reset/")) return <SetPasswordPage config={config} mode="reset" token={path.slice(7)} />;
  if (path === "/forgot") return <ForgotPage config={config} />;
  if (!me) {
    return (
      <LoginPage
        config={config}
        notice={notice}
        onDone={() => {
          setNotice("");
          lastActivity.current = Date.now();
          loadMe();
        }}
      />
    );
  }

  const logout = async () => {
    await api("POST", "/api/auth/logout").catch(() => undefined);
    setNotice("로그아웃했습니다.");
    setMe(null);
  };

  const cardMatch = path.match(/^\/cards\/(\d+)(\/edit)?$/);
  let page;
  if (path === "/account") page = <AccountPage me={me} onChanged={loadMe} />;
  else if (path.startsWith("/settings")) {
    const settings: Record<string, React.ReactNode> = {
      "/settings/departments": <DepartmentsPage />,
      "/settings/raise-guidelines": <GuidelinesPage />,
      "/settings/trash": <TrashPage />,
      "/settings/audit": <AuditPage />,
      "/settings/disposal": <DisposalPage />,
      "/settings/mail": <MailSettingsPage />,
      "/settings/security": <SecuritySettingsPage />,
    };
    const tab = settings[path] ? path : "/settings/users";
    page = (
      <>
        <SettingsTabs path={tab} />
        {settings[path] ?? <UsersPage me={me} onSelfChanged={loadMe} />}
      </>
    );
  } else if (path === "/cards/new") page = <CardFormPage key="new" />;
  else if (cardMatch)
    page = cardMatch[2] ? (
      <CardFormPage key={`edit-${cardMatch[1]}`} cardId={Number(cardMatch[1])} />
    ) : (
      <CardDetailPage key={cardMatch[1]} cardId={Number(cardMatch[1])} />
    );
  else page = <CardsPage />;

  return (
    <Shell me={me} config={config} path={path} onLogout={logout}>
      {page}
    </Shell>
  );
}

export default function App() {
  return (
    <MobileGuard>
      <Inner />
    </MobileGuard>
  );
}
