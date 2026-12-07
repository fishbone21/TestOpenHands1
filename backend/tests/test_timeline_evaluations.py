"""2단계: 이벤트 타임라인과 휴지통, 연도별 평가."""
from datetime import date

from app.common import timeutil
from tests.test_cards import create, hire, to_status


def add_event(client, cid, occurred_on="2026-12-01", title="1차 면접", content="기술 면접 진행"):
    r = client.post(f"/api/cards/{cid}/events", json={"occurred_on": occurred_on, "title": title, "content": content})
    assert r.status_code == 201, r.text
    return r.json()


def user_events(client, cid, deleted=False):
    r = client.get(f"/api/cards/{cid}/events", params={"deleted": str(deleted).lower()})
    assert r.status_code == 200
    return [e for e in r.json() if e["kind"] == "user"]


# ---------------- 이벤트 ----------------


def test_timeline_newest_first(admin_client):
    cid = create(admin_client)["id"]
    add_event(admin_client, cid, "2026-11-01", "서류 접수")
    add_event(admin_client, cid, "2026-12-03", "2차 면접")
    add_event(admin_client, cid, "2026-11-20", "1차 면접")
    assert [e["title"] for e in user_events(admin_client, cid)] == ["2차 면접", "1차 면접", "서류 접수"]


def test_event_requires_date_and_title(admin_client):
    cid = create(admin_client)["id"]
    assert admin_client.post(f"/api/cards/{cid}/events", json={"title": "x"}).status_code == 422
    assert admin_client.post(f"/api/cards/{cid}/events", json={"occurred_on": "2026-12-01", "title": " "}).status_code == 422


def test_edit_event_keeps_revision(admin_client, admin):
    cid = create(admin_client)["id"]
    ev = add_event(admin_client, cid)
    r = admin_client.patch(f"/api/events/{ev['id']}", json={"occurred_on": "2026-12-02", "title": "1차 면접(변경)", "content": "일정 변경"})
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "1차 면접(변경)" and body["updated_at"]
    assert len(body["revisions"]) == 1
    rev = body["revisions"][0]
    assert rev["title"] == "1차 면접" and rev["occurred_on"] == "2026-12-01" and rev["edited_by"] == admin.name


def test_deleted_event_restored_from_trash(admin_client, admin):
    """완료 기준: 삭제한 이벤트를 관리자가 휴지통에서 복구할 수 있다."""
    card = create(admin_client, name="정복구")
    cid = card["id"]
    ev = add_event(admin_client, cid)

    r = admin_client.delete(f"/api/events/{ev['id']}")
    assert r.status_code == 200 and r.json()["deleted_by"] == admin.name and r.json()["deleted_at"]
    assert user_events(admin_client, cid) == []

    # 카드별 '삭제된 이벤트'와 설정 > 휴지통에 모두 보인다
    deleted = user_events(admin_client, cid, deleted=True)
    assert [e["id"] for e in deleted] == [ev["id"]]
    trash = admin_client.get("/api/trash/events").json()
    assert [(t["id"], t["card_name"]) for t in trash] == [(ev["id"], "정복구")]

    r = admin_client.post(f"/api/events/{ev['id']}/restore")
    assert r.status_code == 200 and r.json()["deleted_at"] is None
    assert [e["id"] for e in user_events(admin_client, cid)] == [ev["id"]]
    assert admin_client.get("/api/trash/events").json() == []


def test_deleted_event_cannot_be_edited(admin_client):
    cid = create(admin_client)["id"]
    ev = add_event(admin_client, cid)
    admin_client.delete(f"/api/events/{ev['id']}")
    r = admin_client.patch(f"/api/events/{ev['id']}", json={"occurred_on": "2026-12-01", "title": "x"})
    assert r.status_code == 400


def test_system_events_cannot_be_edited_or_deleted(admin_client):
    cid = create(admin_client)["id"]
    to_status(admin_client, cid, "rejected")
    sys_ev = next(e for e in admin_client.get(f"/api/cards/{cid}/events").json() if e["kind"] == "system")
    assert admin_client.delete(f"/api/events/{sys_ev['id']}").status_code == 403
    r = admin_client.patch(f"/api/events/{sys_ev['id']}", json={"occurred_on": "2026-12-01", "title": "조작"})
    assert r.status_code == 403


def test_user_cannot_manage_events(admin_client, new_client, db):
    from tests.conftest import login, make_user

    cid = create(admin_client)["id"]
    ev = add_event(admin_client, cid)
    make_user(db, "viewer@corp.test")
    user = new_client()
    login(user, "viewer@corp.test")
    assert user.get(f"/api/cards/{cid}/events").status_code == 403
    assert user.post(f"/api/cards/{cid}/events", json={"occurred_on": "2026-12-01", "title": "x"}).status_code == 403
    assert user.patch(f"/api/events/{ev['id']}", json={"occurred_on": "2026-12-01", "title": "x"}).status_code == 403
    assert user.delete(f"/api/events/{ev['id']}").status_code == 403
    assert user.post(f"/api/events/{ev['id']}/restore").status_code == 403


# ---------------- 연도별 평가 ----------------


def test_evaluation_only_for_employed(admin_client):
    cid = create(admin_client)["id"]
    r = admin_client.get(f"/api/cards/{cid}/evaluations").json()
    assert r == {"editable": False, "years": [], "items": []}
    assert admin_client.put(f"/api/cards/{cid}/evaluations/2026", json={"grade": "A", "comment": "우수"}).status_code == 400


def test_evaluation_requires_grade_and_comment(admin_client):
    cid = create(admin_client)["id"]
    hire(admin_client, cid, hired_on="2025-03-01")
    url = f"/api/cards/{cid}/evaluations/2025"
    assert admin_client.put(url, json={"grade": "A"}).status_code == 422
    assert admin_client.put(url, json={"grade": "A", "comment": "  "}).status_code == 422
    assert admin_client.put(url, json={"grade": "E", "comment": "x"}).status_code == 422
    assert admin_client.put(url, json={"comment": "x"}).status_code == 422


def test_evaluation_year_range_follows_today_without_code_change(admin_client, monkeypatch):
    """완료 기준: 2027년이 되어도 평가 연도를 코드 수정 없이 입력할 수 있다."""
    cid = create(admin_client)["id"]
    monkeypatch.setattr(timeutil, "today", lambda: date(2026, 12, 7))
    hire(admin_client, cid, hired_on="2025-03-01")
    url = f"/api/cards/{cid}/evaluations"

    assert admin_client.get(url).json()["years"] == [2026, 2025]
    assert admin_client.put(f"{url}/2024", json={"grade": "B", "comment": "입사 전"}).status_code == 400
    assert admin_client.put(f"{url}/2027", json={"grade": "B", "comment": "아직 아님"}).status_code == 400

    monkeypatch.setattr(timeutil, "today", lambda: date(2027, 1, 2))
    assert admin_client.get(url).json()["years"] == [2027, 2026, 2025]
    r = admin_client.put(f"{url}/2027", json={"grade": "A", "comment": "2027년 평가"})
    assert r.status_code == 200
    assert [(i["year"], i["grade"]) for i in r.json()["items"]] == [(2027, "A")]

    monkeypatch.setattr(timeutil, "today", lambda: date(2031, 6, 1))
    assert admin_client.get(url).json()["years"][0] == 2031
    assert admin_client.put(f"{url}/2031", json={"grade": "C", "comment": "먼 미래"}).status_code == 200


def test_one_evaluation_per_year_with_history(admin_client, admin):
    cid = create(admin_client)["id"]
    hire(admin_client, cid, hired_on="2025-03-01")
    url = f"/api/cards/{cid}/evaluations/2025"
    admin_client.put(url, json={"grade": "B", "comment": "성실함"})
    r = admin_client.put(url, json={"grade": "A", "comment": "성과 우수"})
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["grade"] == "A" and items[0]["updated_by"] == admin.name
    assert [(h["grade"], h["comment"]) for h in items[0]["revisions"]] == [("B", "성실함")]


def test_left_employee_evaluations_until_exit_year(admin_client, monkeypatch):
    monkeypatch.setattr(timeutil, "today", lambda: date(2026, 12, 7))
    cid = create(admin_client)["id"]
    hire(admin_client, cid, hired_on="2023-03-01")
    to_status(admin_client, cid, "left", left_on="2025-06-30", exit_reason="contract_end")
    r = admin_client.get(f"/api/cards/{cid}/evaluations").json()
    assert r["years"] == [2025, 2024, 2023] and r["editable"] is True


def test_user_cannot_see_evaluations(admin_client, new_client, db):
    from tests.conftest import login, make_user

    cid = create(admin_client)["id"]
    make_user(db, "viewer@corp.test")
    user = new_client()
    login(user, "viewer@corp.test")
    assert user.get(f"/api/cards/{cid}/evaluations").status_code == 403
