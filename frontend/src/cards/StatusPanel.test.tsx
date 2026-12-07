import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Card } from "../api";
import { StatusPanel } from "./StatusPanel";

const apiMock = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => apiMock(...a) }));

afterEach(() => {
  cleanup();
  apiMock.mockReset();
});

const card = {
  id: 7, status: "applying", allowed_transitions: ["on_hold", "rejected", "employed"], department: null, position: null,
} as unknown as Card;

describe("StatusPanel", () => {
  it("재직 전환은 부서·보직을 입력하기 전에는 저장할 수 없다", async () => {
    apiMock.mockResolvedValue({ ...card, status: "employed" });
    const onChanged = vi.fn();
    render(<StatusPanel card={card} onChanged={onChanged} />);
    fireEvent.change(screen.getByLabelText("바꿀 상태"), { target: { value: "employed" } });
    const btn = screen.getByRole("button", { name: "변경" }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    expect(screen.getByText(/입력 필요: 부서, 보직/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText("부서 *"), { target: { value: "개발팀" } });
    fireEvent.change(screen.getByLabelText("보직 *"), { target: { value: "백엔드" } });
    expect(btn.disabled).toBe(false);
    fireEvent.click(btn);
    await vi.waitFor(() => expect(onChanged).toHaveBeenCalled());
    const [method, url, body] = apiMock.mock.calls[0];
    expect(method).toBe("POST");
    expect(url).toBe("/api/cards/7/status");
    expect(body).toMatchObject({ to: "employed", department: "개발팀", position: "백엔드" });
  });

  it("허용된 전환만 선택지로 보인다", () => {
    render(<StatusPanel card={{ ...card, status: "rejected", allowed_transitions: ["applying"] } as Card} onChanged={() => undefined} />);
    const options = Array.from((screen.getByLabelText("바꿀 상태") as HTMLSelectElement).options).map((o) => o.textContent);
    expect(options).toEqual(["선택", "지원중(재지원)"]);
  });
});
