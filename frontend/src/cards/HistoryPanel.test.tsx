import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { HistoryPanel } from "./HistoryPanel";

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
const item = (key: string, extra: Record<string, unknown>) => ({
  key, source: "event", source_id: 1, category: "other", date: "2026-12-01", title: key, detail: null, system: false, event: null, ...extra,
});
const history = (items: unknown[]) => ({ items, years: [2026, 2025], categories: {} });

function mockApi(items: unknown[], deleted: unknown[] = [], extra: (m: string, u: string) => unknown = () => undefined) {
  apiMock.mockImplementation((method: string, url: string) => {
    const x = extra(method, url);
    if (x !== undefined) return Promise.resolve(x);
    if (url.includes("/history")) return Promise.resolve(history(items));
    if (url.includes("deleted=true")) return Promise.resolve(deleted);
    return Promise.resolve({});
  });
}

describe("HistoryPanel", () => {
  it("한 줄 입력창에서 Enter를 누르면 일반 이벤트로 저장한다", async () => {
    mockApi([]);
    render(<HistoryPanel cardId={1} reloadKey={0} />);
    const title = screen.getByLabelText("이벤트 제목");
    fireEvent.change(title, { target: { value: "교육 이수" } });
    fireEvent.keyDown(title, { key: "Enter" });
    await vi.waitFor(() => expect(apiMock.mock.calls.some(([m]) => m === "POST")).toBe(true));
    const post = apiMock.mock.calls.find(([m]) => m === "POST")!;
    expect(post[1]).toBe("/api/cards/1/events");
    expect(post[2]).toMatchObject({ title: "교육 이수" });
  });

  it("종류·연도 필터를 고르면 조건을 붙여 다시 불러오고, 금액은 켤 때만 요청한다", async () => {
    mockApi([]);
    const { rerender } = render(<HistoryPanel cardId={1} reloadKey={0} />);
    await screen.findByRole("option", { name: "2025" });
    fireEvent.click(screen.getByRole("button", { name: "상담" }));
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("GET", "/api/cards/1/history?category=counsel"));
    fireEvent.change(screen.getByLabelText("연도 필터"), { target: { value: "2025" } });
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("GET", "/api/cards/1/history?category=counsel&year=2025"));
    expect(apiMock.mock.calls.some(([, u]) => String(u).includes("amounts"))).toBe(false);
    rerender(<HistoryPanel cardId={1} reloadKey={0} amounts />);
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("GET", "/api/cards/1/history?category=counsel&year=2025&amounts=true"));
  });

  it("상담 항목을 누르면 상세 내용을 불러와 펼친다", async () => {
    mockApi([item("counsel-7", { source: "counsel", source_id: 7, category: "counsel", title: "2025 연말 상담 (상담자: 김팀장)" })], [], (_m, u) =>
      u === "/api/counsels/7" ? { id: 7, content: "올해 목표 달성", opinion: null, follow_up: "교육 지원", files: [], context: null } : undefined,
    );
    render(<HistoryPanel cardId={1} reloadKey={0} />);
    fireEvent.click(await screen.findByRole("button", { name: /2025 연말 상담/ }));
    expect(await screen.findByText("올해 목표 달성")).toBeTruthy();
    expect(apiMock).toHaveBeenCalledWith("GET", "/api/counsels/7");
  });

  it("시스템 기록에는 수정·삭제 버튼이 없고, 일반 이벤트에는 있다", async () => {
    mockApi([
      item("event-1", { system: true, category: "move", title: "상태 변경: 퇴사 → 재직", event: ev(1, "상태 변경: 퇴사 → 재직", { kind: "system" }) }),
      item("event-2", { source_id: 2, title: "교육", event: ev(2, "교육") }),
    ]);
    render(<HistoryPanel cardId={1} reloadKey={0} />);
    await screen.findByText("상태 변경: 퇴사 → 재직");
    expect(screen.getAllByRole("button", { name: "수정" })).toHaveLength(1);
  });

  it("삭제된 이벤트를 복구할 수 있다", async () => {
    mockApi([], [ev(5, "지운 메모", { deleted_at: "2026-12-02T00:00:00Z", deleted_by: "관리자1" })]);
    render(<HistoryPanel cardId={1} reloadKey={0} />);
    fireEvent.click(await screen.findByRole("button", { name: /삭제된 이벤트 1건/ }));
    fireEvent.click(screen.getByRole("button", { name: "복구" }));
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("POST", "/api/events/5/restore"));
  });
});
