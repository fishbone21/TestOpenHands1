from sqlalchemy import select

from app.admin.models import User
from app.cli import create_admin, main


def test_create_admin(db, monkeypatch):
    assert create_admin("Boss@Corp.test", "대표", "Strong-pass1", force=False) == 0
    u = db.scalar(select(User))
    assert u.email == "boss@corp.test" and u.role == "admin" and u.status == "active"
    assert u.totp_enabled is False  # 첫 로그인에서 OTP 등록


def test_create_admin_rejects_weak_password(db):
    assert create_admin("boss@corp.test", "대표", "weak", force=False) == 1
    assert db.scalar(select(User)) is None


def test_create_admin_only_once_without_force(db):
    assert create_admin("a@corp.test", "A", "Strong-pass1", force=False) == 0
    assert create_admin("b@corp.test", "B", "Strong-pass1", force=False) == 1
    assert create_admin("b@corp.test", "B", "Strong-pass1", force=True) == 0


def test_cli_entry(db, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "Strong-pass1")
    assert main(["create_admin", "--email", "c@corp.test", "--name", "C"]) == 0
