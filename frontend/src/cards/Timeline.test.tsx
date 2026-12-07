import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Timeline } from "./Timeline";

const apiMock = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => apiMock(...a) }));

afterEach(() => {
  cleanup();
  apiMock.mockReset();
});

const ev = (id: number, title: string, extra = {}) => ({
  id, card_id: 1, kind: "user", occurred_on: "2026-12-01", title, content: null, data: null, created_by: "관리자1",
  created_at: "2026-12-01T00:00:00Z", updated_at: null, deleted_at: null, deleted_by: null, revisions: [], ...extra,
});

describe("Timeline", () => {
  it("한 줄 입력창에서 Enter를 누르면 바로 저장한다", async () => {
    apiMock.mockImplementation((method: string) => Promise.resolve(method === "GET" ? [] : ev(9, "1차 면접")));
    render(<Timeline cardId={1} reloadKey={0} />);
    const title = screen.getByLabelText("이벤트 제목");
    fireEvent.change(title, { target: { value: "1차 면접" } });
    fireEvent.keyDown(title, { key: "Enter" });
    await vi.waitFor(() => expect(apiMock.mock.calls.some(([m]) => m === "POST")).toBe(true));
    const post = apiMock.mock.calls.find(([m]) => m === "POST")!;
    expect(post[1]).toBe("/api/cards/1/events");
    expect(post[2]).toMatchObject({ title: "1차 면접" });
  });

  it("삭제된 이벤트를 복구할 수 있다", async () => {
    apiMock.mockImplementation((method: string, url: string) => {
      if (method === "GET" && url.includes("deleted=true")) return Promise.resolve([ev(5, "지운 메모", { deleted_at: "2026-12-02T00:00:00Z", deleted_by: "관리자1" })]);
      if (method === "GET") return Promise.resolve([]);
      return Promise.resolve(ev(5, "지운 메모"));
    });
    render(<Timeline cardId={1} reloadKey={0} />);
    fireEvent.click(await screen.findByRole("button", { name: /삭제된 이벤트 1건/ }));
    fireEvent.click(screen.getByRole("button", { name: "복구" }));
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("POST", "/api/events/5/restore"));
  });

  it("시스템 이벤트에는 수정·삭제 버튼이 없다", async () => {
    apiMock.mockImplementation((_m: string, url: string) =>
      Promise.resolve(url.includes("deleted=true") ? [] : [ev(1, "상태 변경: 지원중 → 재직", { kind: "system" })]),
    );
    render(<Timeline cardId={1} reloadKey={0} />);
    await screen.findByText("상태 변경: 지원중 → 재직");
    expect(screen.queryByRole("button", { name: "수정" })).toBeNull();
  });
});
