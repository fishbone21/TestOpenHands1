import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Card, Department } from "../api";
import { StatusPanel } from "./StatusPanel";

const apiMock = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => apiMock(...a) }));

afterEach(() => {
  cleanup();
  apiMock.mockReset();
});

const depts: Department[] = [
  { id: 1, name: "개발팀", active: true, sort: 0, card_count: 0 },
  { id: 2, name: "영업팀", active: true, sort: 1, card_count: 0 },
  { id: 3, name: "폐지팀", active: false, sort: 2, card_count: 0 },
];
const card = { id: 7, status: "employed", allowed_transitions: ["left"], department: "개발팀", position: "사원" } as unknown as Card;

describe("StatusPanel", () => {
  it("퇴사는 사유를 고르기 전에는 저장할 수 없다", async () => {
    apiMock.mockResolvedValue({ ...card, status: "left" });
    const onChanged = vi.fn();
    render(<StatusPanel card={card} departments={depts} onChanged={onChanged} />);
    fireEvent.change(screen.getByLabelText("바꿀 상태"), { target: { value: "left" } });
    const btn = screen.getByRole("button", { name: "변경" }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    expect(screen.getByText(/입력 필요: 퇴사 사유/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("사유 *"), { target: { value: "voluntary" } });
    expect(btn.disabled).toBe(false);
    fireEvent.click(btn);
    await vi.waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(apiMock.mock.calls[0][2]).toMatchObject({ to: "left", exit_reason: "voluntary" });
  });

  it("재입사는 사용 중인 부서만 고를 수 있다", () => {
    render(<StatusPanel card={{ ...card, status: "left", allowed_transitions: ["employed"] } as Card} departments={depts} onChanged={() => undefined} />);
    const statusOpts = Array.from((screen.getByLabelText("바꿀 상태") as HTMLSelectElement).options).map((o) => o.textContent);
    expect(statusOpts).toEqual(["선택", "재직(재입사)"]);
    fireEvent.change(screen.getByLabelText("바꿀 상태"), { target: { value: "employed" } });
    const deptOpts = Array.from((screen.getByLabelText("부서 *") as HTMLSelectElement).options).map((o) => o.textContent);
    expect(deptOpts).toEqual(["선택", "개발팀", "영업팀"]);
  });
});
