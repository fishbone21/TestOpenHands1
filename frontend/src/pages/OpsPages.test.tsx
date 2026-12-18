import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { AuditPage } from "./AuditPage";
import { MailSettingsPage, SecuritySettingsPage } from "./SystemSettingsPages";
import { RecentAccess } from "../cards/RecentAccess";
import { Watermark } from "../components/Watermark";

const apiMock = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => apiMock(...a) }));

afterEach(() => {
  cleanup();
  apiMock.mockReset();
  window.history.replaceState(null, "", "/");
});

const settings = {
  smtp_host: "mail.corp.test", smtp_port: 587, smtp_user: "hr", smtp_password_set: true, smtp_from: "hr@corp.test",
  smtp_starttls: true, smtp_ssl: false, login_warning: "경고", footer_notice: "하단", ip_allowlist_enabled: true,
  ip_allowlist: ["192.168.1.0/24"], retention_years_after_leave: 3, audit_retention_years: 3, current_ip: "192.168.1.50", current_ip_allowed: true,
};

describe("운영 보안 화면", () => {
  it("워터마크에 조회자 이름과 시각이 들어간다", () => {
    render(<Watermark name="관리자1" />);
    expect(screen.getByTestId("watermark").getAttribute("data-text")).toMatch(/^관리자1 · /);
  });

  it("최근 접속 기록은 실패·새 IP·허용 IP 밖을 굵게 표시한다", async () => {
    apiMock.mockResolvedValue([
      { id: 2, at: "2026-12-18T01:00:00Z", user_name: "관리자1", user_email: "a@corp.test", ip: "203.0.113.5", action: "ip_blocked", result: "허용되지 않은 IP 접속 시도", failure: false, new_ip: false, disallowed: true, highlight: true },
      { id: 1, at: "2026-12-18T00:00:00Z", user_name: "관리자1", user_email: "a@corp.test", ip: "192.168.1.50", action: "login_success", result: "로그인 성공", failure: false, new_ip: false, disallowed: false, highlight: false },
    ]);
    render(<RecentAccess />);
    const rows = await screen.findAllByRole("row");
    expect(rows[0].className).toBe("strong");
    expect(rows[0].textContent).toContain("허용 IP 밖");
    expect(rows[1].className).toBe("");
    expect(apiMock).toHaveBeenCalledWith("GET", "/api/audit-logs/recent-access?limit=10");
  });

  it("감사 로그는 주소의 분류 조건으로 바로 조회한다", async () => {
    window.history.replaceState(null, "", "/settings/audit?category=access");
    apiMock.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 100, categories: { access: "접속" }, retention_years: 3 });
    render(<AuditPage />);
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("GET", "/api/audit-logs?category=access"));
    expect(await screen.findByText("기록이 없습니다.")).toBeTruthy();
  });

  it("허용 IP 목록을 줄 단위로 저장하고 현재 IP를 보여 준다", async () => {
    apiMock.mockImplementation(() => Promise.resolve(settings));
    render(<SecuritySettingsPage />);
    expect(await screen.findByText("192.168.1.50")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("허용 IP 목록"), { target: { value: "192.168.1.0/24\n10.8.0.0/24\n" } });
    fireEvent.click(screen.getByRole("button", { name: "저장" }));
    await vi.waitFor(() => expect(apiMock.mock.calls.some(([m]) => m === "PUT")).toBe(true));
    const body = apiMock.mock.calls.find(([m]) => m === "PUT")![2];
    expect(body).toMatchObject({ ip_allowlist: ["192.168.1.0/24", "10.8.0.0/24"], ip_allowlist_enabled: true, smtp_password: null });
    expect(body).not.toHaveProperty("current_ip");
  });

  it("SMTP 비밀번호는 입력했을 때만 보낸다", async () => {
    apiMock.mockImplementation(() => Promise.resolve(settings));
    render(<MailSettingsPage />);
    expect(((await screen.findByLabelText("비밀번호")) as HTMLInputElement).placeholder).toContain("저장됨");
    fireEvent.change(screen.getByLabelText("SMTP 서버"), { target: { value: "smtp.new.test" } });
    fireEvent.click(screen.getByRole("button", { name: "저장" }));
    await vi.waitFor(() => expect(apiMock.mock.calls.some(([m]) => m === "PUT")).toBe(true));
    expect(apiMock.mock.calls.find(([m]) => m === "PUT")![2]).toMatchObject({ smtp_host: "smtp.new.test", smtp_password: null, smtp_starttls: true, smtp_ssl: false });
  });
});
