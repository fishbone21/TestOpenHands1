import { navigate } from "../router";

export const SETTINGS_TABS = [
  { path: "/settings/users", label: "관리자 계정" },
  { path: "/settings/departments", label: "부서 목록" },
  { path: "/settings/raise-guidelines", label: "권장 인상률" },
  { path: "/settings/trash", label: "휴지통" },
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
