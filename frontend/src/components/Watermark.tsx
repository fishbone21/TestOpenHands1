import { useEffect, useState } from "react";

/** 카드 화면 워터마크: 조회자 이름과 조회 시각을 옅게 반복 표시한다(spec 8장). 클릭·선택을 막지 않는다. */
export function Watermark({ name }: { name: string }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 60_000);
    return () => window.clearInterval(t);
  }, []);
  const stamp = now.toLocaleString("ko-KR", { dateStyle: "short", timeStyle: "short" });
  const text = `${name} · ${stamp}`;
  const esc = text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="360" height="200">` +
    `<text x="20" y="120" transform="rotate(-20 180 100)" font-family="sans-serif" font-size="16" fill="rgba(0,0,0,0.07)">${esc}</text></svg>`;
  return (
    <div
      className="watermark"
      data-testid="watermark"
      aria-hidden="true"
      data-text={text}
      style={{ backgroundImage: `url("data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}")` }}
    />
  );
}
