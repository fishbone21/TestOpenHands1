from datetime import timedelta

import pyotp
import pytest
from sqlalchemy import select

from app.admin.models import OneTimeToken, User
from app.common import mailer
from app.common.timeutil import utcnow
from tests.conftest import PASSWORD, link_token, login, make_user


def _invite(client, email="new@corp.test", role="user", name="신규"):
    r = client.post("/api/admin/users", json={"name": name, "email": email, "role": role})
    assert r.status_code == 201, r.text
    return r.json()


def test_user_cannot_access_admin_api(client, db):
    make_user(db, "u@corp.test")
    login(client, "u@corp.test")
    assert client.get("/api/admin/users").status_code == 403
    assert client.post("/api/admin/users", json={"name": "x", "email": "x@corp.test"}).status_code == 403


def test_invite_flow_user_sets_password_and_logs_in(admin_client, new_client, outbox):
    """완료 기준: 초대 메일의 링크로 사용자가 비밀번호를 설정하고 로그인한다."""
    res = _invite(admin_client)
    assert res["mail_sent"] is True and res["link"] is None
    assert res["user"]["status"] == "invited"
    mail = outbox[-1]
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
    assert r.json() == {"next": "done"}
    assert guest.get("/api/auth/me").json()["role"] == "user"


def test_invite_expires_after_72h(admin_client, new_client, db, outbox):
    _invite(admin_client)
    token = link_token(outbox[-1], "invite")
    tok = db.scalar(select(OneTimeToken))
    assert timedelta(hours=71) < tok.expires_at - utcnow() <= timedelta(hours=72)
    tok.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert new_client().post("/api/auth/invite/accept", json={"token": token, "password": "Welcome-123"}).status_code == 400


def test_resend_invite_invalidates_old_link(admin_client, new_client, outbox):
    uid = _invite(admin_client)["user"]["id"]
    old = link_token(outbox[-1], "invite")
    assert admin_client.post(f"/api/admin/users/{uid}/resend-invite").status_code == 200
    new = link_token(outbox[-1], "invite")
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
    _invite(admin_client, email="boss@corp.test", role="admin")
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


def test_last_admin_cannot_be_demoted(admin_client, admin):
    """완료 기준: 마지막 관리자는 삭제·강등할 수 없다."""
    r = admin_client.patch(f"/api/admin/users/{admin.id}/role", json={"role": "user"})
    assert r.status_code == 409
    assert "마지막 관리자" in r.json()["detail"]


def test_last_admin_cannot_be_disabled(admin_client, admin):
    r = admin_client.post(f"/api/admin/users/{admin.id}/disable")
    assert r.status_code == 409


def test_invited_admin_does_not_count_as_active(admin_client, admin):
    _invite(admin_client, email="boss@corp.test", role="admin")
    assert admin_client.patch(f"/api/admin/users/{admin.id}/role", json={"role": "user"}).status_code == 409


def test_demote_and_disable_when_other_admin_exists(admin_client, admin, db, new_client, outbox):
    secret = pyotp.random_base32()
    a2 = make_user(db, "admin2@corp.test", role="admin", totp_secret=secret)
    c2 = new_client()
    login(c2, a2.email, totp_secret=secret)

    r = admin_client.patch(f"/api/admin/users/{a2.id}/role", json={"role": "user"})
    assert r.status_code == 200 and r.json()["role"] == "user"
    assert any("권한 변경" in m["Subject"] for m in outbox)
    # 역할이 바뀐 사용자는 다시 로그인해야 한다
    assert c2.get("/api/auth/me").status_code == 401
    # 이제 admin 혼자 → 강등 불가
    assert admin_client.patch(f"/api/admin/users/{admin.id}/role", json={"role": "user"}).status_code == 409

    # 다시 승격 후 첫 관리자를 비활성화
    admin_client.patch(f"/api/admin/users/{a2.id}/role", json={"role": "admin"})
    r = admin_client.post(f"/api/admin/users/{admin.id}/disable")
    assert r.status_code == 200 and r.json()["status"] == "disabled"
    # 비활성화된 본인 세션은 즉시 끊긴다
    assert admin_client.get("/api/auth/me").status_code == 401
    # 남은 관리자 a2는 마지막이므로 강등 불가
    login(c2, a2.email, totp_secret=secret)
    assert c2.patch(f"/api/admin/users/{a2.id}/role", json={"role": "user"}).status_code == 409


def test_disable_and_enable_user(admin_client, db, new_client):
    u = make_user(db, "u@corp.test")
    uc = new_client()
    login(uc, "u@corp.test")
    assert admin_client.post(f"/api/admin/users/{u.id}/disable").json()["status"] == "disabled"
    assert uc.get("/api/auth/me").status_code == 401
    assert uc.post("/api/auth/login", json={"email": "u@corp.test", "password": PASSWORD}).status_code == 401
    assert admin_client.post(f"/api/admin/users/{u.id}/enable").json()["status"] == "active"
    assert uc.post("/api/auth/login", json={"email": "u@corp.test", "password": PASSWORD}).status_code == 200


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
