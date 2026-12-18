import { describe, expect, it } from "vitest";
import { fmtSize, missingForTransition, ymRange } from "./labels";

describe("missingForTransition", () => {
  it("재입사는 재입사일·부서·보직이 모두 필요하다", () => {
    expect(missingForTransition("employed", {})).toEqual(["재입사일", "부서", "보직"]);
    expect(missingForTransition("employed", { hired_on: "2026-12-01", department: " ", position: "대리" })).toEqual(["부서"]);
    expect(missingForTransition("employed", { hired_on: "2026-12-01", department: "개발팀", position: "대리" })).toEqual([]);
  });
  it("퇴사는 퇴사일·사유가 필요하다", () => {
    expect(missingForTransition("left", { left_on: "2026-12-01" })).toEqual(["퇴사 사유"]);
    expect(missingForTransition("left", { left_on: "2026-12-01", exit_reason: "voluntary" })).toEqual([]);
  });
});

describe("format", () => {
  it("연월 구간과 파일 크기", () => {
    expect(ymRange("2024-06", null)).toBe("2024-06 ~ ?");
    expect(ymRange(null, null)).toBe("");
    expect(fmtSize(2048)).toBe("2KB");
    expect(fmtSize(3 * 1024 * 1024)).toBe("3.0MB");
  });
});
