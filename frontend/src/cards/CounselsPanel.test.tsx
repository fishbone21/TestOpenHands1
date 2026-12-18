import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { CounselsPanel } from "./CounselsPanel";

const apiMock = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => apiMock(...a) }));

afterEach(() => {
  cleanup();
  apiMock.mockReset();
});

const summary = (id: number, extra = {}) => ({
  id, kind: "year_end", year: 2025, held_on: "2025-12-15", special_type: null, title: null, counselors: "김팀장", file_count: 0,
  created_by: "관리자1", created_at: "2025-12-15T00:00:00Z", updated_at: null, deleted_at: null, ...extra,
});
const ctx = {
  year: 2025, grade: "A", evaluation_status: "confirmed",
  salary_changes: [{ effective_on: "2025-01-01", change_type: "regular", before: 50_000_000, after: 54_000_000, raise_rate: 8 }],
  bonuses: [{ paid_on: "2025-12-20", kind: "performance", amount: 3_000_000 }], bonus_total: 3_000_000,
};
const empty = { notice: "", year_end: [], special: [], deleted: [] };

describe("CounselsPanel", () => {
  it("연말 상담 입력 화면에 주의 문구와 그 해 평가·연봉·보너스를 보여 주고 저장한다", async () => {
    apiMock.mockImplementation((method: string, url: string) => {
      if (url.includes("/year-context/")) return Promise.resolve(ctx);
      if (method === "POST") return Promise.resolve({ ...summary(1), content: "x", opinion: null, follow_up: null, files: [], revisions: [], context: ctx, notice: "" });
      return Promise.resolve(empty);
    });
    render(<CounselsPanel cardId={3} years={[2026, 2025]} reloadKey={0} />);
    fireEvent.click(await screen.findByRole("button", { name: "연말 상담 추가" }));
    expect(screen.getByRole("note").textContent).toContain("민감 정보는 최소한으로");
    fireEvent.change(screen.getByLabelText("상담 연도"), { target: { value: "2025" } });
    expect(await screen.findByLabelText("2025년 평가·보상")).toBeTruthy();
    expect(screen.getByText(/54,000,000원/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("상담자"), { target: { value: "김팀장, 이본부장" } });
    fireEvent.change(screen.getByLabelText("상담 내용"), { target: { value: "목표 달성\n내년 계획" } });
    fireEvent.click(screen.getByRole("button", { name: "저장" }));
    await vi.waitFor(() => expect(apiMock.mock.calls.some(([m]) => m === "POST")).toBe(true));
    const post = apiMock.mock.calls.find(([m]) => m === "POST")!;
    expect(post[1]).toBe("/api/cards/3/counsels");
    expect(post[2]).toMatchObject({ kind: "year_end", year: 2025, counselors: "김팀장, 이본부장", content: "목표 달성\n내년 계획", special_type: null });
  });

  it("이미 연말 상담이 있는 연도는 새로 고를 수 없다", async () => {
    apiMock.mockImplementation((_m: string, url: string) =>
      Promise.resolve(url.includes("/year-context/") ? ctx : { ...empty, year_end: [summary(1)] }),
    );
    render(<CounselsPanel cardId={3} years={[2026, 2025]} reloadKey={0} />);
    fireEvent.click(await screen.findByRole("button", { name: "연말 상담 추가" }));
    const opts = Array.from((screen.getByLabelText("상담 연도") as HTMLSelectElement).options).map((o) => o.value);
    expect(opts).toEqual(["2026"]);
  });

  it("특별 상담은 유형·제목을 함께 보낸다", async () => {
    apiMock.mockImplementation((method: string) =>
      Promise.resolve(method === "POST" ? { ...summary(2, { kind: "special" }), content: "", files: [], revisions: [], context: null } : empty),
    );
    render(<CounselsPanel cardId={3} years={[2026]} reloadKey={0} />);
    fireEvent.click(await screen.findByRole("button", { name: "특별 상담 추가" }));
    fireEvent.change(screen.getByLabelText("상담 유형"), { target: { value: "resignation" } });
    fireEvent.change(screen.getByLabelText("제목"), { target: { value: "퇴사 고민" } });
    fireEvent.change(screen.getByLabelText("상담자"), { target: { value: "김팀장" } });
    fireEvent.change(screen.getByLabelText("상담 내용"), { target: { value: "내용" } });
    fireEvent.click(screen.getByRole("button", { name: "저장" }));
    await vi.waitFor(() => expect(apiMock.mock.calls.some(([m]) => m === "POST")).toBe(true));
    expect(apiMock.mock.calls.find(([m]) => m === "POST")![2]).toMatchObject({ kind: "special", special_type: "resignation", title: "퇴사 고민", year: null });
  });

  it("목록을 누르면 상세를 불러오고, 수정 이력과 휴지통 복구를 제공한다", async () => {
    apiMock.mockImplementation((_m: string, url: string) => {
      if (url === "/api/counsels/1")
        return Promise.resolve({
          ...summary(1), content: "현재 내용", opinion: "교육 요청", follow_up: null, updated_by: null, files: [], context: ctx, notice: "",
          revisions: [{ held_on: "2025-12-15", year: 2025, special_type: null, title: null, counselors: "김팀장", content: "처음 내용", opinion: null, follow_up: null, edited_by: "관리자2", edited_at: "2025-12-16T00:00:00Z" }],
        });
      return Promise.resolve({ ...empty, year_end: [summary(1)], deleted: [summary(9, { kind: "special", title: "지운 상담", deleted_at: "2025-12-20T00:00:00Z" })] });
    });
    render(<CounselsPanel cardId={3} years={[2025]} reloadKey={0} />);
    fireEvent.click(await screen.findByRole("button", { name: /2025 연말 상담/ }));
    expect(await screen.findByText("현재 내용")).toBeTruthy();
    expect(screen.getByText("교육 요청")).toBeTruthy();
    expect(screen.getByText("수정 이력 1건")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /삭제된 상담 1건/ }));
    fireEvent.click(screen.getByRole("button", { name: "복구" }));
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("POST", "/api/counsels/9/restore"));
  });
});
