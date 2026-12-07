import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MobileGuard } from "./MobileGuard";

function setEnv(width: number, ua: string) {
  Object.defineProperty(window, "innerWidth", { value: width, configurable: true });
  Object.defineProperty(navigator, "userAgent", { value: ua, configurable: true });
}

afterEach(cleanup);

describe("MobileGuard", () => {
  it("휴대폰에서는 안내만 보이고 앱은 렌더링하지 않는다", () => {
    setEnv(390, "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile/15E148");
    render(<MobileGuard><div>로그인 화면</div></MobileGuard>);
    expect(screen.getByRole("alert").textContent).toContain("모바일은 지원하지 않습니다. PC에서 접속해 주세요.");
    expect(screen.queryByText("로그인 화면")).toBeNull();
  });
  it("PC에서는 앱을 보여준다", () => {
    setEnv(1440, "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0");
    render(<MobileGuard><div>로그인 화면</div></MobileGuard>);
    expect(screen.getByText("로그인 화면")).toBeTruthy();
  });
});
