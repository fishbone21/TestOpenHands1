import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { EvaluationsPanel } from "./EvaluationsPanel";

const apiMock = vi.fn();
const uploadMock = vi.fn();
vi.mock("../api", async (orig) => ({
  ...(await orig<typeof import("../api")>()),
  api: (...a: unknown[]) => apiMock(...a),
  upload: (...a: unknown[]) => uploadMock(...a),
}));

afterEach(() => {
  cleanup();
  apiMock.mockReset();
  uploadMock.mockReset();
});

const empty = { years: [2026, 2025], items: [] };

describe("EvaluationsPanel", () => {
  it("등급과 코멘트를 넣어야 확정할 수 있다", async () => {
    apiMock.mockResolvedValue(empty);
    render(<EvaluationsPanel cardId={4} reloadKey={0} />);
    fireEvent.click(await screen.findByText("2025"));
    const confirm = screen.getByRole("button", { name: "확정" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "A" }));
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("최종 평가 코멘트"), { target: { value: "목표 달성" } });
    expect(confirm.disabled).toBe(false);
    fireEvent.click(confirm);
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("PUT", "/api/cards/4/evaluations/2025", expect.objectContaining({ grade: "A", comment: "목표 달성", confirm: true })));
  });

  it("평가 파일은 종류와 함께 올린다", async () => {
    apiMock.mockResolvedValue(empty);
    uploadMock.mockResolvedValue(empty);
    render(<EvaluationsPanel cardId={4} reloadKey={0} />);
    fireEvent.click(await screen.findByText("2026"));
    const f = new File(["%PDF-"], "팀장평가.pdf");
    fireEvent.change(screen.getByLabelText("+ 팀장평가 파일 추가"), { target: { files: [f] } });
    await vi.waitFor(() => expect(uploadMock).toHaveBeenCalled());
    expect(uploadMock.mock.calls[0][0]).toBe("/api/cards/4/evaluations/2026/files");
    expect(uploadMock.mock.calls[0][2]).toEqual({ kind: "eval_leader" });
  });
});
