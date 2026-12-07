"""공통 암호화 모듈. 민감 필드는 Fernet(AES-128-CBC + HMAC)으로 암호화해 저장한다."""
from cryptography.fernet import Fernet

from app.config import get_settings


def _fernet() -> Fernet:
    return Fernet(get_settings().encryption_key.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()


def blind_index(value: str) -> str:
    """암호화한 필드를 같은 값끼리 찾기 위한 HMAC-SHA256 인덱스(원문은 복원할 수 없다)."""
    import hashlib
    import hmac

    key = hashlib.sha256(b"blind-index:" + get_settings().encryption_key.encode()).digest()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()
