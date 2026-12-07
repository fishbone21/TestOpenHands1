import { describe, expect, it } from "vitest";
import { folderOptions, missingForTransition, ymRange } from "./labels";

describe("missingForTransition", () => {
  it("재직 전환은 입사일·부서·보직이 모두 필요하다", () => {
    expect(missingForTransition("employed", {})).toEqual(["입사일", "부서", "보직"]);
    expect(missingForTransition("employed", { hired_on: "2026-12-01", department: " ", position: "백엔드" })).toEqual(["부서"]);
    expect(missingForTransition("employed", { hired_on: "2026-12-01", department: "개발팀", position: "백엔드" })).toEqual([]);
  });
  it("퇴사는 퇴사일·사유, 보류는 사유·재검토일이 필요하다", () => {
    expect(missingForTransition("left", { left_on: "2026-12-01" })).toEqual(["퇴사 사유"]);
    expect(missingForTransition("on_hold", { hold_reason: "연락 대기" })).toEqual(["재검토일"]);
    expect(missingForTransition("rejected", {})).toEqual([]);
  });
});

describe("folderOptions", () => {
  it("상위 폴더 아래에 하위 폴더를 이어 붙인다", () => {
    const opts = folderOptions([
      { id: 2, name: "백엔드", parent_id: 1, card_count: 0 },
      { id: 3, name: "2025", parent_id: null, card_count: 0 },
      { id: 1, name: "2026 상반기", parent_id: null, card_count: 0 },
    ]);
    expect(opts.map((o) => o.label)).toEqual(["2025", "2026 상반기", "2026 상반기 > 백엔드"]);
    expect(opts[2].depth).toBe(1);
  });
});

describe("ymRange", () => {
  it("재직 중이면 현재로 표시한다", () => {
    expect(ymRange("2024-06", null, true)).toBe("2024-06 ~ 현재");
    expect(ymRange(null, "2020-02")).toBe("? ~ 2020-02");
    expect(ymRange(null, null)).toBe("");
  });
});
