import { ReactNode } from "react";
import { Me, PublicConfig } from "../api";
import { IconCards, IconCreate, IconLogout, IconSettings, IconUser } from "../components/Icons";
import { navigate } from "../router";

const MENU = [
  { path: "/cards/new", label: "인사카드 생성", icon: <IconCreate />, adminOnly: true },
  { path: "/cards", label: "인사카드 보기", icon: <IconCards />, adminOnly: false },
  { path: "/settings/users", label: "설정", icon: <IconSettings />, adminOnly: true },
];

export function Shell({ me, config, path, onLogout, children }: {
  me: Me; config: PublicConfig; path: string; onLogout: () => void; children: ReactNode;
}) {
  const isAdmin = me.role === "admin";
  const active = (p: string) =>
    p === "/cards" ? path === "/cards" || (path.startsWith("/cards/") && path !== "/cards/new") : path.startsWith(p);
  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          {config.app_name} v{config.app_version}
        </div>
        <div className="topbar-right">
          <a href="/account" onClick={(e) => { e.preventDefault(); navigate("/account"); }} className="iconlink">
            <IconUser /> {me.name} ({isAdmin ? "관리자" : "사용자"})
          </a>
          <button className="link iconlink" onClick={onLogout}>
            <IconLogout /> 로그아웃
          </button>
        </div>
      </header>
      <nav className="sidenav" aria-label="주 메뉴">
        {MENU.filter((m) => isAdmin || !m.adminOnly).map((m) => (
          <a key={m.path} href={m.path} className={active(m.path) ? "active" : ""}
            onClick={(e) => { e.preventDefault(); navigate(m.path); }}>
            {m.icon}
            <span>{m.label}</span>
          </a>
        ))}
      </nav>
      <main className="content">{children}</main>
      <footer className="footer">
        <span>{config.footer_notice}</span>
        {isAdmin && <span>이번 달 토큰 사용량: 0</span>}
      </footer>
    </div>
  );
}

export function Placeholder({ title }: { title: string }) {
  return (
    <section>
      <h2>{title}</h2>
      <p className="muted">이 화면은 다음 단계에서 구현됩니다. (1단계: 기반과 계정)</p>
    </section>
  );
}
