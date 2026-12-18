import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Salary } from "../api";
import { CompensationPanel, evalYears, previousSalary, SalaryForm } from "./CompensationPanel";

const apiMock = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => apiMock(...a) }));

afterEach(() => {
  cleanup();
  apiMock.mockReset();
});

const sal = (id: number, effective_on: string, after: number) => ({ id, effective_on, after, before: null, change_type: "regular" }) as unknown as Salary;

describe("CompensationPanel", () => {
  it("펼치기 전에는 연봉을 불러오지 않는다", async () => {
    apiMock.mockResolvedValue({ current_salary: 54000000, current_since: "2025-01-01", scheduled: null, salary_changes: [], bonuses: [], bonus_by_year: [], deleted_salary_changes: [], deleted_bonuses: [] });
    render(<CompensationPanel cardId={1} years={[2025]} reloadKey={0} />);
    expect(apiMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "연봉·보너스 보기" }));
    expect(await screen.findByText("현재 연봉 54,000,000원")).toBeTruthy();
  });
});

describe("SalaryForm", () => {
  it("변경 전 연봉을 직전 기록에서 채우고 인상률과 권장 대비를 보여 준다", async () => {
    apiMock.mockResolvedValue({ eval_year: 2025, apply_year: 2026, grade: "A", rate: 8, table_year: 2026 });
    const onSave = vi.fn();
    const history = [sal(1, "2024-01-01", 50000000), sal(2, "2025-01-01", 54000000)];
    render(<SalaryForm cardId={1} years={[2026, 2025]} existing={null} history={history} onSave={onSave} onCancel={() => undefined} />);
    expect((screen.getByLabelText("변경 전 연봉") as HTMLInputElement).value).toBe("54,000,000");
    fireEvent.change(screen.getByLabelText("변경 후 연봉"), { target: { value: "58860000" } });
    expect(screen.getByText("+9.00%")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("연결 평가 연도"), { target: { value: "2025" } });
    const note = await screen.findByRole("note");
    expect(note.textContent).toContain("권장 인상률 +8.00%");
    expect(note.textContent).toContain("참고 금액 58,320,000원");
    expect(note.textContent).toContain("권장 대비 +1.00%p");
    // 참고 금액으로 자동으로 바꾸지 않는다
    expect((screen.getByLabelText("변경 후 연봉") as HTMLInputElement).value).toBe("58,860,000");
    fireEvent.click(screen.getByRole("button", { name: "저장" }));
    expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ before: 54000000, after: 58860000, eval_year: 2025 }));
  });
});

describe("helpers", () => {
  it("평가 연도와 직전 연봉", () => {
    const y = new Date().getFullYear();
    expect(evalYears([{ hired_on: "2024-03-02" }])[0]).toBe(y);
    expect(evalYears([{ hired_on: "2024-03-02" }]).at(-1)).toBe(2024);
    expect(previousSalary([sal(1, "2024-01-01", 1), sal(2, "2025-01-01", 2)], "2024-06-01")).toBe(1);
    expect(previousSalary([sal(1, "2024-01-01", 1)], "2024-01-01")).toBeNull();
  });
});
