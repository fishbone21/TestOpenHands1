import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MoneyInput } from "./MoneyInput";
import { diffPp, pct, raiseRate, won } from "../cards/labels";

afterEach(cleanup);

describe("MoneyInput", () => {
  it("숫자만 받고 쉼표를 보여 준다", () => {
    const onChange = vi.fn();
    const { rerender } = render(<MoneyInput aria-label="금액" value={null} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("금액"), { target: { value: "54,000,000원abc" } });
    expect(onChange).toHaveBeenCalledWith(54000000);
    rerender(<MoneyInput aria-label="금액" value={54000000} onChange={onChange} />);
    expect((screen.getByLabelText("금액") as HTMLInputElement).value).toBe("54,000,000");
    fireEvent.change(screen.getByLabelText("금액"), { target: { value: "" } });
    expect(onChange).toHaveBeenLastCalledWith(null);
  });
});

describe("금액·비율 표시", () => {
  it("서버와 같은 반올림", () => {
    expect(raiseRate(54000000, 58320000)).toBe(8);
    expect(raiseRate(54000000, 55555555)).toBe(2.88);
    expect(raiseRate(null, 1)).toBeNull();
    expect(won(58320000)).toBe("58,320,000원");
    expect(pct(-10)).toBe("-10.00%");
    expect(diffPp(1)).toBe("권장 대비 +1.00%p");
  });
});
