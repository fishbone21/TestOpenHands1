import { describe, expect, it } from "vitest";
import { isMobileUserAgent, isUnsupported } from "./device";
import { passwordPolicyError } from "./password";

const DESKTOP = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36";
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1";
const ANDROID = "Mozilla/5.0 (Linux; Android 15; SM-S928N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36";
const IPAD_DESKTOP_MODE = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15";

describe("모바일 차단", () => {
  it("휴대폰 UA는 폭과 무관하게 차단", () => {
    expect(isUnsupported(1400, IPHONE)).toBe(true);
    expect(isUnsupported(1400, ANDROID)).toBe(true);
  });
  it("iPadOS(데스크톱 모드)는 터치 지점으로 구분", () => {
    expect(isMobileUserAgent(IPAD_DESKTOP_MODE, 5)).toBe(true);
    expect(isMobileUserAgent(IPAD_DESKTOP_MODE, 0)).toBe(false);
  });
  it("PC라도 폭 1024px 미만이면 차단", () => {
    expect(isUnsupported(1023, DESKTOP)).toBe(true);
    expect(isUnsupported(1024, DESKTOP)).toBe(false);
  });
});

describe("비밀번호 정책", () => {
  it("서버와 같은 규칙", () => {
    expect(passwordPolicyError("Ab1!")).not.toBeNull();
    expect(passwordPolicyError("abcdefghi1")).not.toBeNull();
    expect(passwordPolicyError("abcdefgh1!")).toBeNull();
  });
});
