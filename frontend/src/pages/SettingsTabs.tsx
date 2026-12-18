import { navigate } from "../router";

export const SETTINGS_TABS = [
  { path: "/settings/users", label: "관리자 계정" },
  { path: "/settings/audit", label: "감사 로그" },
  { path: "/settings/trash", label: "휴지통" },
  { path: "/settings/disposal", label: "파기 대상" },
  { path: "/settings/departments", label: "부서 목록" },
  { path: "/settings/raise-guidelines", label: "권장 인상률" },
  { path: "/settings/mail", label: "이메일(SMTP)" },
  { path: "/settings/security", label: "경고문·허용 IP" },
];

/** 설정 하위 화면 탭 */
export function SettingsTabs({ path }: { path: string }) {
  return (
    <nav className="tabs" aria-label="설정 메뉴">
      {SETTINGS_TABS.map((t) => (
        <a key={t.path} href={t.path} className={path === t.path ? "on" : ""} onClick={(e) => { e.preventDefault(); navigate(t.path); }}>
          {t.label}
        </a>
      ))}
    </nav>
  );
}
