import pyotp

from app.common.crypto import decrypt, encrypt
from app.common.security import hash_password, password_policy_error, verify_password, verify_totp


def test_password_policy():
    assert password_policy_error("Ab1!") is not None  # 너무 짧음
    assert password_policy_error("abcdefghij") is not None  # 1종
    assert password_policy_error("abcdefghi1") is not None  # 2종
    assert password_policy_error("abcdefgh1!") is None  # 3종, 10자
    assert password_policy_error("한글비밀번호입니다1!a") is None


def test_password_hash_is_argon2_and_verifies():
    h = hash_password("Passw0rd!x")
    assert h.startswith("$argon2")
    assert verify_password(h, "Passw0rd!x")
    assert not verify_password(h, "wrong")
    assert not verify_password(None, "anything")


def test_encrypt_roundtrip():
    token = encrypt("SECRET")
    assert token != "SECRET"
    assert decrypt(token) == "SECRET"


def test_totp():
    s = pyotp.random_base32()
    assert verify_totp(s, pyotp.TOTP(s).now())
    assert not verify_totp(s, "abc")
    assert not verify_totp(s, "")
