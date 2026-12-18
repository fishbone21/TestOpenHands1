from datetime import timedelta

import pyotp
from sqlalchemy import select

from app.admin.models import LoginSession, User
from app.common.timeutil import utcnow
from tests.conftest import PASSWORD, link_token, login, make_user


def test_csrf_required(client, db):
    make_user(db, "u@corp.test")
    r = client.post("/api/auth/login", json={"email": "u@corp.test", "password": PASSWORD}, headers={"X-CSRF-Token": "bad"})
    assert r.status_code == 403


def test_public_config_has_login_warning(client):
    r = client.get("/api/public/config")
    assert r.status_code == 200
    assert "권한이 없는 사람의 접속을 금지합니다" in r.json()["login_warning"]
    assert r.json()["app_version"] == "0.2"


def test_user_login_logout(client, db):
    make_user(db, "u@corp.test")
    r = client.post("/api/auth/login", json={"email": "U@corp.test ", "password": PASSWORD})
    assert r.json() == {"next": "done"}
    me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["email"] == "u@corp.test"
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_session_cookie_flags(client, db):
    make_user(db, "u@corp.test")
    r = client.post("/api/auth/login", json={"email": "u@corp.test", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie


def test_wrong_password_generic_message(client, db):
    make_user(db, "u@corp.test")
    r1 = client.post("/api/auth/login", json={"email": "u@corp.test", "password": "nope"})
    r2 = client.post("/api/auth/login", json={"email": "nobody@corp.test", "password": "nope"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json()


def test_lock_after_five_failures(client, db):
    make_user(db, "u@corp.test")
    for _ in range(4):
        assert client.post("/api/auth/login", json={"email": "u@corp.test", "password": "x"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "u@corp.test", "password": "x"})
    assert r.status_code == 423
    # 올바른 비밀번호도 잠금 동안은 거부
    r = client.post("/api/auth/login", json={"email": "u@corp.test", "password": PASSWORD})
    assert r.status_code == 423
    assert "분 후" in r.json()["detail"]
    # 15분 경과 후에는 로그인 가능
    u = db.scalar(select(User).where(User.email == "u@corp.test"))
    u.locked_until = utcnow() - timedelta(seconds=1)
    db.commit()
    assert client.post("/api/auth/login", json={"email": "u@corp.test", "password": PASSWORD}).status_code == 200


def test_idle_timeout_30_minutes(client, db):
    make_user(db, "u@corp.test")
    login(client, "u@corp.test")
    assert client.get("/api/auth/me").status_code == 200
    sess = db.scalar(select(LoginSession))
    sess.last_seen_at = utcnow() - timedelta(minutes=31)
    db.commit()
    assert client.get("/api/auth/me").status_code == 401
    assert db.scalar(select(LoginSession)) is None


def test_activity_extends_session(client, db):
    make_user(db, "u@corp.test")
    login(client, "u@corp.test")
    sess = db.scalar(select(LoginSession))
    sess.last_seen_at = utcnow() - timedelta(minutes=29)
    db.commit()
    assert client.get("/api/auth/me").status_code == 200
    db.expire_all()
    assert utcnow() - db.scalar(select(LoginSession)).last_seen_at < timedelta(minutes=1)


def test_disabled_user_cannot_login(client, db):
    make_user(db, "u@corp.test", status="disabled")
    assert client.post("/api/auth/login", json={"email": "u@corp.test", "password": PASSWORD}).status_code == 401


# ---------------------------------------------------------------- 2단계 인증


def test_admin_requires_totp_code(client, admin):
    r = client.post("/api/auth/login", json={"email": admin.email, "password": PASSWORD})
    assert r.json() == {"next": "totp"}
    # OTP 전에는 보호된 API 접근 불가
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/admin/users").status_code == 401
    assert client.post("/api/auth/login/totp", json={"code": "000000"}).status_code == 401
    r = client.post("/api/auth/login/totp", json={"code": pyotp.TOTP(admin.totp_plain).now()})
    assert r.json() == {"next": "done"}
    assert client.get("/api/admin/users").status_code == 200


def test_admin_without_totp_must_register(client, db):
    make_user(db, "boss@corp.test", role="admin")
    r = client.post("/api/auth/login", json={"email": "boss@corp.test", "password": PASSWORD})
    assert r.json() == {"next": "totp_setup"}
    assert client.get("/api/auth/me").status_code == 401
    setup = client.post("/api/auth/login/totp-setup/start").json()
    assert setup["qr_svg"].startswith("data:image/svg+xml")
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    assert client.post("/api/auth/login/totp-setup/confirm", json={"code": "123456"}).status_code == 400
    r = client.post("/api/auth/login/totp-setup/confirm", json={"code": pyotp.TOTP(setup["secret"]).now()})
    assert r.json() == {"next": "done"}
    assert client.get("/api/auth/me").json()["totp_enabled"] is True
    u = db.scalar(select(User).where(User.email == "boss@corp.test"))
    db.refresh(u)
    assert u.totp_secret_enc and setup["secret"] not in u.totp_secret_enc  # 암호화 저장


def test_totp_failures_lock_account(client, admin):
    client.post("/api/auth/login", json={"email": admin.email, "password": PASSWORD})
    codes = []
    for _ in range(5):
        codes.append(client.post("/api/auth/login/totp", json={"code": "000000"}).status_code)
    assert codes[:4] == [401] * 4 and codes[4] == 423


def test_user_optional_totp(client, db):
    make_user(db, "u@corp.test")
    login(client, "u@corp.test")
    setup = client.post("/api/auth/me/totp/start").json()
    assert client.post("/api/auth/me/totp/confirm", json={"code": pyotp.TOTP(setup["secret"]).now()}).status_code == 204
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"email": "u@corp.test", "password": PASSWORD})
    assert r.json() == {"next": "totp"}
    client.post("/api/auth/login/totp", json={"code": pyotp.TOTP(setup["secret"]).now()})
    assert client.post("/api/auth/me/totp/disable", json={"password": PASSWORD}).status_code == 204
    assert client.get("/api/auth/me").json()["totp_enabled"] is False


def test_admin_cannot_disable_totp(admin_client):
    assert admin_client.post("/api/auth/me/totp/disable", json={"password": PASSWORD}).status_code == 400


# ---------------------------------------------------------------- 비밀번호


def test_change_password(client, db):
    make_user(db, "u@corp.test")
    login(client, "u@corp.test")
    r = client.post("/api/auth/me/password", json={"current_password": PASSWORD, "new_password": "short"})
    assert r.status_code == 400
    r = client.post("/api/auth/me/password", json={"current_password": PASSWORD, "new_password": "NewPassw0rd!"})
    assert r.status_code == 204
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"email": "u@corp.test", "password": "NewPassw0rd!"}).status_code == 200


def test_self_service_password_reset(client, db, outbox):
    make_user(db, "u@corp.test")
    # 없는 계정도 같은 응답
    r = client.post("/api/auth/password-reset/request", json={"email": "nobody@corp.test"})
    assert r.status_code == 202 and outbox == []
    r = client.post("/api/auth/password-reset/request", json={"email": "u@corp.test"})
    assert r.status_code == 202 and len(outbox) == 1
    token = link_token(outbox[0], "reset")
    assert client.get(f"/api/auth/password-reset/{token}").json()["email"] == "u@corp.test"
    assert client.post("/api/auth/password-reset/confirm", json={"token": token, "password": "weak"}).status_code == 400
    assert client.post("/api/auth/password-reset/confirm", json={"token": token, "password": "Brand-new-pw1"}).status_code == 204
    # 재사용 불가
    assert client.post("/api/auth/password-reset/confirm", json={"token": token, "password": "Brand-new-pw2"}).status_code == 400
    assert client.post("/api/auth/login", json={"email": "u@corp.test", "password": "Brand-new-pw1"}).status_code == 200


def test_reset_clears_lock_and_sessions(client, new_client, db, outbox):
    make_user(db, "u@corp.test")
    other = new_client()
    login(other, "u@corp.test")
    for _ in range(5):
        client.post("/api/auth/login", json={"email": "u@corp.test", "password": "x"})
    client.post("/api/auth/password-reset/request", json={"email": "u@corp.test"})
    token = link_token(outbox[-1], "reset")
    client.post("/api/auth/password-reset/confirm", json={"token": token, "password": "Brand-new-pw1"})
    assert client.post("/api/auth/login", json={"email": "u@corp.test", "password": "Brand-new-pw1"}).status_code == 200
    assert other.get("/api/auth/me").status_code == 401


def test_expired_reset_token(client, db, outbox):
    from app.admin.models import OneTimeToken

    make_user(db, "u@corp.test")
    client.post("/api/auth/password-reset/request", json={"email": "u@corp.test"})
    token = link_token(outbox[0], "reset")
    tok = db.scalar(select(OneTimeToken))
    tok.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert client.get(f"/api/auth/password-reset/{token}").status_code == 400
