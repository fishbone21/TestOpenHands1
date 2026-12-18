/** 금액 입력: 숫자만 받고 입력 중 천 단위 쉼표를 보여 준다(spec 7장). 값은 원 단위 정수 또는 null. */
export function MoneyInput({ value, onChange, ...rest }: {
  value: number | null;
  onChange: (v: number | null) => void;
  "aria-label"?: string;
  required?: boolean;
  placeholder?: string;
}) {
  return (
    <span className="money">
      <input
        {...rest}
        inputMode="numeric"
        value={value === null ? "" : value.toLocaleString("ko-KR")}
        onChange={(e) => {
          const digits = e.target.value.replace(/\D/g, "").slice(0, 12);
          onChange(digits ? Number(digits) : null);
        }}
      />
      <span className="muted">원</span>
    </span>
  );
}
