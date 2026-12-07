import { ReactNode } from "react";
import { PublicConfig } from "../api";

/** 로그인 전 화면 공통 틀: 상단 제목 + 경고문 */
export function PublicFrame({ config, title, children }: { config: PublicConfig; title: string; children: ReactNode }) {
  return (
    <div className="public">
      <div className="public-box">
        <div className="brand">
          {config.app_name} v{config.app_version}
        </div>
        <h1>{title}</h1>
        {children}
        <p className="warning">{config.login_warning}</p>
      </div>
    </div>
  );
}
