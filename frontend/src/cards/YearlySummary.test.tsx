import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { YearlySummary } from "./YearlySummary";

const apiMock = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => apiMock(...a) }));
afterEach(() => {
  cleanup();
  apiMock.mockReset();
});

const row = (year: number, extra = {}) => ({
  year, grade: null, year_end_salary: null, raise_rate: null, guideline_rate: null, diff_pp: null, bonus_total: null,
  year_end_counsel: null, special_counsel_count: 0, ...extra,
});

describe("YearlySummary", () => {
  it("최신 연도부터 한 줄씩 보여 주고, 금액은 켤 때만 보인다", async () => {
    apiMock.mockResolvedValue([
      row(2024),
      row(2025, { grade: "A", year_end_salary: 58_320_000, raise_rate: 8, guideline_rate: 7, diff_pp: 1, bonus_total: 4_000_000, year_end_counsel: "2025-12-15", special_counsel_count: 2 }),
    ]);
    const { rerender } = render(<YearlySummary cardId={1} reloadKey={0} />);
    const first = (await screen.findAllByRole("row"))[1];
    expect(first.textContent).toContain("2025");
    expect(first.textContent).toContain("+8.00%");
    expect(first.textContent).toContain("권장 대비 +1.00%p");
    expect(first.textContent).not.toContain("58,320,000");
    expect(apiMock).toHaveBeenCalledWith("GET", "/api/cards/1/yearly-summary");
    rerender(<YearlySummary cardId={1} reloadKey={0} amounts />);
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("GET", "/api/cards/1/yearly-summary?amounts=true"));
    expect(await screen.findByText("58,320,000원")).toBeTruthy();
  });
});
