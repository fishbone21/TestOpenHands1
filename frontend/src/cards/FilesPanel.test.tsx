import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { FilesPanel } from "./FilesPanel";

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

const file = (id: number, extra = {}) => ({
  id, category: "onboarding", doc_type: "resume", employment_id: 1, original_name: "이력서.pdf", content_type: "application/pdf",
  size: 2048, previewable: true, uploaded_by: "관리자1", uploaded_at: "2026-12-01T00:00:00Z", ...extra,
});

describe("FilesPanel", () => {
  it("고른 서류 종류로 파일을 올린다", async () => {
    apiMock.mockResolvedValue([]);
    uploadMock.mockResolvedValue(file(1));
    render(<FilesPanel cardId={3} category="onboarding" />);
    fireEvent.change(screen.getByLabelText("서류 종류"), { target: { value: "interview" } });
    const f = new File(["%PDF-"], "면접평가.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByTestId("file-input"), { target: { files: [f] } });
    await vi.waitFor(() => expect(uploadMock).toHaveBeenCalled());
    expect(uploadMock.mock.calls[0][0]).toBe("/api/cards/3/files");
    expect(uploadMock.mock.calls[0][2]).toEqual({ category: "onboarding", doc_type: "interview" });
  });

  it("PDF·이미지는 미리보기 링크, 그 밖은 다운로드만", async () => {
    apiMock.mockResolvedValue([file(1), file(2, { original_name: "자기소개서.docx", previewable: false, doc_type: "cover_letter" })]);
    render(<FilesPanel cardId={3} category="onboarding" />);
    const pdf = await screen.findByRole("link", { name: "이력서.pdf" });
    expect(pdf.getAttribute("href")).toBe("/api/files/1/content?inline=true");
    expect(screen.queryByRole("link", { name: "자기소개서.docx" })).toBeNull();
    expect(screen.getAllByRole("link", { name: "다운로드" })).toHaveLength(2);
  });
});
