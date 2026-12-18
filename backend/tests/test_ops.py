"""E단계: 감사 로그, 최근 접속 기록, 허용 IP, 시스템 설정, 파기 대상 알림, 백업."""
from datetime import datetime, timedelta

import pyotp
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.admin.models import ROLE_ADMIN, LoginSession
from app.card.models import CardEmployment
from app.common import timeutil
from app.config import get_settings
from app.main import create_app
from app.ops import audit, jobs, sysconf
from app.ops.audit import AuditLog
from tests.conftest import PDF, Client, login, make_card, make_user


def logs(db, **where):
    db.expire_all()
    q = select(AuditLog).order_by(AuditLog.id)
    for k, v in where.items():
        q = q.where(getattr(AuditLog, k) == v)
    return list(db.scalars(q))


def client_from(ip):
    return Client(create_app(), base_url="https://testserver", client=(ip, 50000))


# ---------------------------------------------------------------- 접속 기록


def test_login_events_are_recorded_with_new_ip_flag(client, admin, db):
    assert client.post("/api/auth/login", json={"email": admin.email, "password": "wrong-pass1!"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "nobody@corp.test", "password": "x"}).status_code == 401
    login(client, admin.email, totp_secret=admin.totp_plain)
    client.post("/api/auth/logout")
    login(client, admin.email, totp_secret=admin.totp_plain)

    rows = logs(db, category="access")
    assert [r.action for r in rows] == ["login_failure", "login_failure", "login_success", "logout", "login_success"]
    assert rows[1].user_id is None and rows[1].user_email == "nobody@corp.test"
    assert rows[2].flags == "new_ip" and rows[4].flags is None  # 같은 IP 두 번째 로그인
    assert all(r.ip == "192.168.1.50" for r in rows)

    recent = client.get("/api/audit-logs/recent-access").json()
    assert len(recent) == 5 and recent[0]["result"] == "로그인 성공" and recent[0]["highlight"] is False
    assert recent[-1]["failure"] is True and recent[-1]["highlight"] is True
    assert recent[2]["new_ip"] is True


def test_lock_is_recorded(client, admin, db):
    for _ in range(5):
        client.post("/api/auth/login", json={"email": admin.email, "password": "wrong-pass1!"})
    assert [r.action for r in logs(db, category="access")][-1] == "login_locked"


def test_auto_logout_is_recorded(admin_client, admin, db):
    sess = db.scalar(select(LoginSession).where(LoginSession.user_id == admin.id))
    sess.last_seen_at = timeutil.utcnow() - timedelta(hours=1)
    db.commit()
    assert admin_client.get("/api/auth/me").status_code == 401
    assert logs(db, category="access")[-1].action == "auto_logout"


# ---------------------------------------------------------------- 카드 조회·수정·열람


def test_card_view_change_and_sensitive_views(depts, db):
    c = make_card(depts)
    cid = c["id"]
    depts.get(f"/api/cards/{cid}")
    depts.put(f"/api/cards/{cid}", json={**{k: c[k] for k in ("name", "employee_no", "email", "phone", "gender", "employment_type", "memo", "educations", "careers")}, "memo": "메모"})
    depts.post(f"/api/cards/{cid}/salary-changes", json={"effective_on": "2024-03-02", "change_type": "initial", "after": 51_234_567})
    depts.get(f"/api/cards/{cid}/compensation")
    depts.get("/api/cards", params={"show_salary": "true"})
    r = depts.post(f"/api/cards/{cid}/counsels", json={"kind": "special", "held_on": "2025-06-03", "special_type": "grievance", "title": "비밀 제목", "counselors": "본부장", "content": "아주 민감한 상담 내용"})
    counsel_id = r.json()["id"]
    depts.get(f"/api/counsels/{counsel_id}")
    f = depts.post(f"/api/cards/{cid}/files", data={"category": "attachment"}, files={"file": ("홍길동_계약서.pdf", PDF, "application/pdf")}).json()
    depts.get(f"/api/files/{f['id']}/content")
    assert depts.delete(f"/api/files/{f['id']}").status_code == 204
    depts.post(f"/api/cards/{cid}/status", json={"to": "left"})  # 실패한 요청(필수값 없음)은 남지 않는다

    rows = logs(db, card_id=cid)
    labels = [r.label for r in rows]
    assert labels == [
        "직원 등록", "카드 조회", "기본 정보 수정", "연봉 변경 추가", "연봉·보너스 열람", "상담 추가", "상담 상세 열람",
        "파일 업로드", "첨부파일 다운로드", "파일 삭제",
    ]
    assert all(r.user_name == "관리자1" and r.ip == "192.168.1.50" for r in rows)
    assert logs(db, label="목록 연봉 표시")[0].card_id is None
    # 금액·상담 내용·파일 이름은 감사 로그에 남지 않는다
    dump = " ".join(f"{r.label} {r.target}" for r in logs(db))
    for secret in ("51,234,567", "51234567", "민감한", "비밀 제목", "홍길동"):
        assert secret not in dump


def test_audit_log_list_filters(depts, db):
    c = make_card(depts)
    depts.get(f"/api/cards/{c['id']}")
    page = depts.get("/api/audit-logs").json()
    assert page["total"] >= 4 and page["items"][0]["label"] == "카드 조회" and page["retention_years"] == 3
    only = depts.get("/api/audit-logs", params={"category": "settings"}).json()["items"]
    assert {i["label"] for i in only} == {"부서 추가"}
    assert depts.get("/api/audit-logs", params={"card_id": c["id"]}).json()["total"] == 2
    assert depts.get("/api/audit-logs", params={"user": "관리자"}).json()["total"] == page["total"]
    today = timeutil.today().isoformat()
    assert depts.get("/api/audit-logs", params={"date_from": today, "date_to": today}).json()["total"] == page["total"]


def test_audit_log_is_immutable_and_purged_only_after_retention(admin_client, db):
    row = logs(db)[0]
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE audit_logs SET label='x' WHERE id=:i"), {"i": row.id})
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM audit_logs"))
    db.rollback()
    # 오래된 기록 하나를 만들어 정리 대상인지 확인(트리거를 잠시 끄고 날짜만 과거로)
    db.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER audit_logs_no_change"))
    db.execute(text("UPDATE audit_logs SET at = now() - interval '4 years' WHERE id=:i"), {"i": row.id})
    db.execute(text("ALTER TABLE audit_logs ENABLE TRIGGER audit_logs_no_change"))
    db.commit()
    before = len(logs(db))
    assert audit.purge(db, 3) == 1
    assert len(logs(db)) == before - 1


# ---------------------------------------------------------------- 허용 IP


def test_ip_allowlist_blocks_outside_and_logs_once(admin, db):
    outside = client_from("203.0.113.5")
    r = outside.get("/api/public/config")
    assert r.status_code == 403 and "203.0.113.5" in r.json()["detail"]
    outside.cookies.set("insacard_csrf", "t")
    assert outside.post("/api/auth/login", json={"email": admin.email, "password": "x"}).status_code == 403
    assert outside.get("/api/health").status_code == 200
    blocked = logs(db, action="ip_blocked")
    assert len(blocked) == 1 and blocked[0].ip == "203.0.113.5"
    assert client_from("10.20.30.40").get("/api/public/config").status_code == 200


def _settings_body(client, **change):
    cur = client.get("/api/settings/system").json()
    body = {k: v for k, v in cur.items() if k not in ("smtp_password_set", "current_ip", "current_ip_allowed")}
    body.update(change)
    return body


def test_system_settings_save_and_guards(admin_client, admin, db):
    cur = admin_client.get("/api/settings/system").json()
    assert cur["ip_allowlist_enabled"] is True and "192.168.0.0/16" in cur["ip_allowlist"]
    assert cur["current_ip"] == "192.168.1.50" and cur["current_ip_allowed"] is True

    bad = admin_client.put("/api/settings/system", json=_settings_body(admin_client, ip_allowlist=["10.0.0.0/8"]))
    assert bad.status_code == 400 and "192.168.1.50" in bad.json()["detail"]
    assert admin_client.put("/api/settings/system", json=_settings_body(admin_client, ip_allowlist=["999.1.1.1"])).status_code == 400
    assert admin_client.put("/api/settings/system", json=_settings_body(admin_client, retention_years_after_leave=2)).status_code == 422

    body = _settings_body(
        admin_client, ip_allowlist=["192.168.1.0/24"], login_warning="새 경고문", smtp_host="mail.corp.test", smtp_password="s3cret"
    )
    out = admin_client.put("/api/settings/system", json=body).json()
    assert out["ip_allowlist"] == ["192.168.1.0/24"] and out["smtp_password_set"] is True and "smtp_password" not in out
    assert admin_client.get("/api/public/config").json()["login_warning"] == "새 경고문"
    # 비밀번호는 암호화해 저장하고, 비워 보내면 그대로 둔다
    stored = db.execute(text("SELECT value FROM system_settings WHERE key='smtp_password'")).scalar()
    assert "s3cret" not in stored and sysconf.current().smtp_password == "s3cret"
    admin_client.put("/api/settings/system", json=_settings_body(admin_client, smtp_password=None))
    sysconf.invalidate()
    assert sysconf.current().smtp_password == "s3cret"
    # 이제 192.168.2.x는 막힌다
    assert client_from("192.168.2.9").get("/api/public/config").status_code == 403

    changes = [r.label for r in logs(db, category="settings")]
    assert any("허용 IP 목록" in x and "SMTP 비밀번호" in x and "로그인 경고문" in x for x in changes)
    assert not any("s3cret" in x or "192.168.1.0/24" in x for x in changes)


def test_turning_off_allowlist(admin_client):
    admin_client.put("/api/settings/system", json=_settings_body(admin_client, ip_allowlist_enabled=False, ip_allowlist=[]))
    assert client_from("203.0.113.5").get("/api/public/config").status_code == 200


def test_test_mail_goes_to_me(admin_client, admin, outbox):
    r = admin_client.post("/api/settings/system/test-mail").json()
    assert r == {"ok": True, "to": admin.email, "error": None}
    assert outbox[-1]["To"] == admin.email


# ---------------------------------------------------------------- 파기 대상·예약 작업


def _left_long_ago(depts, db, name, years=4):
    c = make_card(depts, name=name, hired_on="2015-01-02")
    depts.post(f"/api/cards/{c['id']}/status", json={"to": "left", "left_on": "2020-01-01", "exit_reason": "voluntary"})
    emp = db.scalar(select(CardEmployment).where(CardEmployment.card_id == c["id"]))
    emp.left_on = timeutil.today().replace(year=timeutil.today().year - years)
    db.commit()
    return c


def test_disposal_targets_and_monthly_notice(depts, db, outbox, admin):
    old = _left_long_ago(depts, db, "오래된퇴사자")
    _left_long_ago(depts, db, "최근퇴사자", years=1)
    make_card(depts, name="재직자")
    out = depts.get("/api/disposal").json()
    assert [t["card_id"] for t in out["targets"]] == [old["id"]] and out["retention_years"] == 3

    other = make_user(db, "admin2@corp.test", role=ROLE_ADMIN, name="관리자2", totp_secret=pyotp.random_base32())
    now = datetime(2027, 1, 1, 9, 0, tzinfo=timeutil.KST)
    outbox.clear()
    jobs.monthly(now)
    assert len(outbox) == 1
    msg = outbox[0]
    assert set(msg["To"].split(", ")) == {admin.email, other.email}
    body = msg.get_content()
    assert "1건" in body and "https://hr.test/settings/disposal" in body and "오래된퇴사자" not in body

    # 수동 파기 뒤에는 파기 기록에 남는다
    assert depts.post(f"/api/cards/{old['id']}/delete", json={"confirm_name": "오래된퇴사자"}).status_code == 204
    out = depts.get("/api/disposal").json()
    assert out["targets"] == [] and out["logs"][0]["card_id"] == old["id"] and out["logs"][0]["actor"] == "관리자1"
    assert logs(db, label="카드 파기")[0].card_id == old["id"]


def test_tick_runs_each_job_once(monkeypatch, db):
    calls = []
    monkeypatch.setattr(jobs, "daily", lambda now: (calls.append("daily"), sysconf.set_job_state(db, "daily", now.date().isoformat())))
    monkeypatch.setattr(jobs, "monthly", lambda now: (calls.append("monthly"), sysconf.set_job_state(db, "monthly", f"{now:%Y-%m}")))
    early = datetime(2027, 2, 1, 2, 0, tzinfo=timeutil.KST)
    jobs.tick(early)
    assert calls == ["monthly"]  # 새벽 3시 전에는 백업하지 않는다
    for minute in (0, 1, 30):
        jobs.tick(early.replace(hour=3, minute=minute))
    assert calls == ["monthly", "daily"]
    jobs.tick(datetime(2027, 2, 2, 4, 0, tzinfo=timeutil.KST))
    assert calls == ["monthly", "daily", "daily"]


def test_backup_round_trip(tmp_path, monkeypatch, depts):
    make_card(depts, name="백업대상")
    s = get_settings()
    monkeypatch.setattr(s, "backup_dir", str(tmp_path / "backups"))
    monkeypatch.setattr(s, "backup_keep_days", 2)
    up = tmp_path / "uploads"
    up.mkdir()
    (up / "abc.bin").write_bytes(b"encrypted-file")
    monkeypatch.setattr(s, "upload_dir", str(up))

    paths = [jobs.run_backup(datetime(2027, 1, d, 3, 0, tzinfo=timeutil.KST)) for d in (1, 2, 3)]
    kept = sorted(p.name for p in (tmp_path / "backups").glob("*.enc"))
    assert kept == [paths[1].name, paths[2].name]  # 보관 개수만 남긴다
    raw = paths[2].read_bytes()
    assert raw.startswith(jobs.MAGIC) and b"PGDMP" not in raw and b"encrypted-file" not in raw
    assert oct(paths[2].stat().st_mode)[-3:] == "600"

    out = tmp_path / "restore"
    jobs.restore_extract(paths[2], out)
    assert (out / "db.dump").read_bytes().startswith(b"PGDMP")
    assert (out / "uploads" / "abc.bin").read_bytes() == b"encrypted-file"


def test_daily_records_backup_result(monkeypatch, db):
    monkeypatch.setattr(jobs, "run_backup", lambda now: (_ for _ in ()).throw(RuntimeError("disk full")))
    jobs.daily(datetime(2027, 1, 5, 3, 0, tzinfo=timeutil.KST))
    assert logs(db, action="backup_failed")[0].label == "백업 실패: RuntimeError"
    assert sysconf.get_job_state(db, "daily") == "2027-01-05"
