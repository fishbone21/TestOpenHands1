import { navigate } from "../router";

const TABS = [
  { path: "/settings/users", label: "사용자" },
  { path: "/settings/trash", label: "휴지통" },
];

/** 설정 하위 화면 탭. 나머지 설정 화면(권한 현황, 감사 로그, 파기 예정 등)은 4단계에서 추가된다. */
export function SettingsTabs({ path }: { path: string }) {
  return (
    <nav className="tabs" aria-label="설정 메뉴">
      {TABS.map((t) => (
        <a key={t.path} href={t.path} className={path === t.path ? "on" : ""} onClick={(e) => { e.preventDefault(); navigate(t.path); }}>
          {t.label}
        </a>
      ))}
    </nav>
  );
}
