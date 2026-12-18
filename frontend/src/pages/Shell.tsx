import { ReactNode } from "react";
import { Me, PublicConfig } from "../api";
import { Watermark } from "../components/Watermark";
import { IconCards, IconCreate, IconLogout, IconSettings, IconUser } from "../components/Icons";
import { navigate } from "../router";

const MENU = [
  { path: "/cards/new", label: "직원 등록", icon: <IconCreate /> },
  { path: "/cards", label: "인사카드 보기", icon: <IconCards /> },
  { path: "/settings/users", label: "설정", icon: <IconSettings /> },
];

export function Shell({ me, config, path, onLogout, children }: {
  me: Me; config: PublicConfig; path: string; onLogout: () => void; children: ReactNode;
}) {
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
            <IconUser /> {me.name} (관리자)
          </a>
          <button className="link iconlink" onClick={onLogout}>
            <IconLogout /> 로그아웃
          </button>
        </div>
      </header>
      <nav className="sidenav" aria-label="주 메뉴">
        {MENU.map((m) => (
          <a key={m.path} href={m.path} className={active(m.path) ? "active" : ""}
            onClick={(e) => { e.preventDefault(); navigate(m.path); }}>
            {m.icon}
            <span>{m.label}</span>
          </a>
        ))}
      </nav>
      <main className="content">{children}</main>
      {path.startsWith("/cards/") && path !== "/cards/new" && <Watermark name={me.name} />}
      <footer className="footer">
        <span>{config.footer_notice}</span>
      </footer>
    </div>
  );
}
