from datetime import timedelta

import pyotp
import pytest
from sqlalchemy import select

from app.admin.models import OneTimeToken, User
from app.common import mailer
from app.common.timeutil import utcnow
from tests.conftest import PASSWORD, link_token, login, make_user


def _invite(client, email="new@corp.test", name="신규"):
    r = client.post("/api/admin/users", json={"name": name, "email": email})
    assert r.status_code == 201, r.text
    return r.json()


def _invite_mail(outbox):
    return [m for m in outbox if "초대" in m["Subject"]][-1]


def test_legacy_user_role_cannot_access_admin_api(client, db):
    """v0.2에서 일반 사용자 역할은 없다. 남아 있는 예전 계정이 있어도 관리 기능은 막힌다."""
    make_user(db, "u@corp.test")
    login(client, "u@corp.test")
    assert client.get("/api/admin/users").status_code == 403
    assert client.post("/api/admin/users", json={"name": "x", "email": "x@corp.test"}).status_code == 403


def test_invite_flow_admin_sets_password_and_registers_otp(admin_client, new_client, outbox):
    """초대는 항상 관리자 계정이다. 링크에서 비밀번호를 설정하고, 첫 로그인 때 OTP를 등록한다."""
    res = _invite(admin_client)
    assert res["mail_sent"] is True and res["link"] is None
    assert res["user"]["status"] == "invited"
    mail = next(m for m in outbox if m["To"] == "new@corp.test")
    assert mail["To"] == "new@corp.test" and "초대" in mail["Subject"]
    assert "72시간" in mail.get_content()
    token = link_token(mail, "invite")

    guest = new_client()
    info = guest.get(f"/api/auth/invite/{token}")
    assert info.json() == {"name": "신규", "email": "new@corp.test"}
    # 초대 수락 전에는 로그인 불가
    assert guest.post("/api/auth/login", json={"email": "new@corp.test", "password": "Welcome-123"}).status_code == 401
    assert guest.post("/api/auth/invite/accept", json={"token": token, "password": "weakpass"}).status_code == 400
    assert guest.post("/api/auth/invite/accept", json={"token": token, "password": "Welcome-123"}).status_code == 204
    assert guest.post("/api/auth/invite/accept", json={"token": token, "password": "Welcome-123"}).status_code == 400
    r = guest.post("/api/auth/login", json={"email": "new@corp.test", "password": "Welcome-123"})
    assert r.json() == {"next": "totp_setup"}


def test_invite_expires_after_72h(admin_client, new_client, db, outbox):
    _invite(admin_client)
    token = link_token(_invite_mail(outbox), "invite")
    tok = db.scalar(select(OneTimeToken))
    assert timedelta(hours=71) < tok.expires_at - utcnow() <= timedelta(hours=72)
    tok.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert new_client().post("/api/auth/invite/accept", json={"token": token, "password": "Welcome-123"}).status_code == 400


def test_resend_invite_invalidates_old_link(admin_client, new_client, outbox):
    uid = _invite(admin_client)["user"]["id"]
    old = link_token(_invite_mail(outbox), "invite")
    assert admin_client.post(f"/api/admin/users/{uid}/resend-invite").status_code == 200
    new = link_token(_invite_mail(outbox), "invite")
    g = new_client()
    assert g.get(f"/api/auth/invite/{old}").status_code == 400
    assert g.get(f"/api/auth/invite/{new}").status_code == 200


def test_duplicate_email_rejected(admin_client, admin):
    r = admin_client.post("/api/admin/users", json={"name": "x", "email": admin.email.upper()})
    assert r.status_code == 409


def test_mail_failure_returns_link(admin_client, monkeypatch):
    from app.admin import service

    monkeypatch.setattr(service, "send_mail", lambda *a, **k: False)
    res = _invite(admin_client)
    assert res["mail_sent"] is False
    assert res["link"].startswith("https://hr.test/invite/")


def test_invite_admin_notifies_all_admins(admin_client, db, outbox):
    make_user(db, "admin2@corp.test", role="admin", totp_secret=pyotp.random_base32())
    _invite(admin_client, email="boss@corp.test")
    notices = [m for m in outbox if "관리자 추가" in m["Subject"]]
    assert len(notices) == 1
    to = notices[0]["To"]
    assert "admin@corp.test" in to and "admin2@corp.test" in to


def test_admin_sends_reset_link(admin_client, new_client, db, outbox):
    u = make_user(db, "u@corp.test")
    res = admin_client.post(f"/api/admin/users/{u.id}/send-reset").json()
    assert res["mail_sent"] is True
    token = link_token(outbox[-1], "reset")
    g = new_client()
    assert g.post("/api/auth/password-reset/confirm", json={"token": token, "password": "Reset-pass-1"}).status_code == 204
    assert g.post("/api/auth/login", json={"email": "u@corp.test", "password": "Reset-pass-1"}).status_code == 200


# ---------------------------------------------------------------- 마지막 관리자 보호


def test_role_change_api_removed(admin_client, admin):
    """역할은 관리자 하나뿐이라 강등 API가 없다."""
    assert admin_client.patch(f"/api/admin/users/{admin.id}/role", json={"role": "user"}).status_code in (404, 405)


def test_last_admin_cannot_be_disabled(admin_client, admin):
    """완료 기준: 마지막 관리자는 비활성화할 수 없다."""
    r = admin_client.post(f"/api/admin/users/{admin.id}/disable")
    assert r.status_code == 409
    assert "마지막 관리자" in r.json()["detail"]


def test_invited_admin_does_not_count_as_active(admin_client, admin):
    _invite(admin_client, email="boss@corp.test")
    assert admin_client.post(f"/api/admin/users/{admin.id}/disable").status_code == 409


def test_disable_when_other_admin_exists(admin_client, admin, db, new_client, outbox):
    secret = pyotp.random_base32()
    a2 = make_user(db, "admin2@corp.test", role="admin", totp_secret=secret)
    c2 = new_client()
    login(c2, a2.email, totp_secret=secret)

    r = admin_client.post(f"/api/admin/users/{admin.id}/disable")
    assert r.status_code == 200 and r.json()["status"] == "disabled"
    assert any("비활성화" in m["Subject"] for m in outbox)
    # 비활성화된 본인 세션은 즉시 끊긴다
    assert admin_client.get("/api/auth/me").status_code == 401
    # 남은 관리자 a2는 마지막이므로 비활성화 불가
    assert c2.post(f"/api/admin/users/{a2.id}/disable").status_code == 409


def test_disable_and_enable_admin(admin_client, db, new_client, outbox):
    secret = pyotp.random_base32()
    u = make_user(db, "a2@corp.test", role="admin", totp_secret=secret)
    uc = new_client()
    login(uc, "a2@corp.test", totp_secret=secret)
    assert admin_client.post(f"/api/admin/users/{u.id}/disable").json()["status"] == "disabled"
    assert uc.get("/api/auth/me").status_code == 401
    assert uc.post("/api/auth/login", json={"email": "a2@corp.test", "password": PASSWORD}).status_code == 401
    assert admin_client.post(f"/api/admin/users/{u.id}/enable").json()["status"] == "active"
    assert uc.post("/api/auth/login", json={"email": "a2@corp.test", "password": PASSWORD}).status_code == 200
    assert any("다시 활성화" in m.get_content() for m in outbox)


def test_reset_totp(admin_client, db, new_client):
    secret = pyotp.random_base32()
    a2 = make_user(db, "admin2@corp.test", role="admin", totp_secret=secret)
    assert admin_client.post(f"/api/admin/users/{a2.id}/reset-totp").json()["totp_enabled"] is False
    r = new_client().post("/api/auth/login", json={"email": a2.email, "password": PASSWORD})
    assert r.json() == {"next": "totp_setup"}


def test_list_users(admin_client, db):
    make_user(db, "u@corp.test")
    users = admin_client.get("/api/admin/users").json()
    assert {u["email"] for u in users} == {"admin@corp.test", "u@corp.test"}
    assert "password_hash" not in users[0] and "totp_secret_enc" not in users[0]
