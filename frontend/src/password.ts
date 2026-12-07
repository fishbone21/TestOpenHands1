/** 백엔드와 같은 비밀번호 정책(spec 8장). 화면에서 미리 안내하는 용도이고, 최종 검사는 서버가 한다. */
export function passwordPolicyError(pw: string): string | null {
  if (pw.length < 10) return "비밀번호는 10자 이상이어야 합니다.";
  let kinds = 0;
  if (/[A-Za-z]/.test(pw)) kinds++;
  if (/[0-9]/.test(pw)) kinds++;
  if (/[^A-Za-z0-9]/.test(pw)) kinds++;
  if (kinds < 3) return "비밀번호는 영문, 숫자, 특수문자를 모두 포함해야 합니다.";
  return null;
}
