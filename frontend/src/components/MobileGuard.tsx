import { ReactNode, useEffect, useState } from "react";
import { isUnsupported, UNSUPPORTED_MESSAGE } from "../device";
import { IconMonitor } from "./Icons";

function check() {
  return isUnsupported(window.innerWidth, navigator.userAgent, navigator.maxTouchPoints || 0);
}

/** 모바일·좁은 화면이면 자식(앱 전체)을 렌더링하지 않고 안내 문구만 보여준다. */
export function MobileGuard({ children }: { children: ReactNode }) {
  const [blocked, setBlocked] = useState(check);
  useEffect(() => {
    const on = () => setBlocked(check());
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  if (blocked) {
    return (
      <div className="mobile-block" role="alert">
        <IconMonitor />
        <p>{UNSUPPORTED_MESSAGE}</p>
      </div>
    );
  }
  return <>{children}</>;
}
