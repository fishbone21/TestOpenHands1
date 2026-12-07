/** spec 9장: 화면 폭 1024px 미만이거나 모바일 기기면 미지원 안내만 보여준다. */
export const MIN_WIDTH = 1024;

const MOBILE_UA = /Android|iPhone|iPad|iPod|Mobile|Windows Phone|BlackBerry|Opera Mini|IEMobile/i;

export function isMobileUserAgent(ua: string, maxTouchPoints = 0): boolean {
  if (MOBILE_UA.test(ua)) return true;
  // iPadOS 13+ 는 데스크톱 Safari(Macintosh)로 보고하므로 터치 지점 수로 구분한다
  return /Macintosh/.test(ua) && maxTouchPoints > 1;
}

export function isUnsupported(width: number, ua: string, maxTouchPoints = 0): boolean {
  return width < MIN_WIDTH || isMobileUserAgent(ua, maxTouchPoints);
}

export const UNSUPPORTED_MESSAGE = "모바일은 지원하지 않습니다. PC에서 접속해 주세요.";
