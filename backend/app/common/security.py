"""비밀번호 해시·정책, 토큰, OTP."""
import hashlib
import re
import secrets

import pyotp
import segno
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_ph = PasswordHasher()

PASSWORD_MIN_LENGTH = 10


def password_policy_error(password: str) -> str | None:
    """spec 8장: 10자 이상, 영문·숫자·특수문자 중 3종 이상. 위반 시 안내 문구를 돌려준다."""
    if len(password) < PASSWORD_MIN_LENGTH:
        return f"비밀번호는 {PASSWORD_MIN_LENGTH}자 이상이어야 합니다."
    kinds = 0
    kinds += bool(re.search(r"[A-Za-z]", password))
    kinds += bool(re.search(r"[0-9]", password))
    kinds += bool(re.search(r"[^A-Za-z0-9]", password))
    if kinds < 3:
        return "비밀번호는 영문, 숫자, 특수문자를 모두 포함해야 합니다."
    return None


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:
        # 타이밍 차이를 줄이기 위해 더미 검증
        try:
            _ph.verify(_DUMMY_HASH, password)
        except Exception:
            pass
        return False
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


_DUMMY_HASH = _ph.hash("dummy-password-for-timing")


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_totp_secret() -> str:
    return pyotp.random_base32()


def verify_totp(secret: str, code: str) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit():
        return False
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def totp_uri(secret: str, account: str, issuer: str = "인사카드") -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=issuer)


def qr_svg_data_uri(data: str) -> str:
    return segno.make(data, error="m").svg_data_uri(scale=5)


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_valid_email(value: str) -> bool:
    """사내 도메인(.local 등)도 허용하는 단순 형식 검사."""
    return bool(_EMAIL_RE.match(value or "")) and len(value) <= 254
