"""A단계: 내부 직원 카드(재직 고정 등록, 재직↔퇴사, 부서·보직 이력, 부서 목록, 목록·검색, 이벤트·휴지통, 수동 삭제)."""
from datetime import timedelta

from sqlalchemy import select, text

from app.card.models import Card, CardAssignment
from app.common import timeutil
from tests.conftest import login, make_card, make_user


# ---------------------------------------------------------------- 등록


def test_card_is_always_created_employed(depts):
    c = make_card(depts, employee_no="E-001", email="kim@corp.test", phone="010-1234-5678", employment_type="contract")
    assert c["status"] == "employed"
    assert c["allowed_transitions"] == ["left"]
    assert c["employments"][0]["hired_on"] == "2024-03-02"
    assert c["department"] == "개발팀" and c["position"] == "사원"
    assert c["assignments"][0]["effective_on"] == "2024-03-02"
    assert c["employment_type"] == "contract"
    ev = depts.get(f"/api/cards/{c['id']}/events").json()
    assert ev[0]["kind"] == "system" and ev[0]["occurred_on"] == "2024-03-02"


def test_status_in_body_is_ignored(depts):
    c = make_card(depts, status="applying")
    assert c["status"] == "employed"


def test_hired_on_department_position_required(depts):
    for missing in ("hired_on", "department", "position"):
        body = {"name": "x", "hired_on": "2024-01-01", "department": "개발팀", "position": "사원"}
        body.pop(missing)
        assert depts.post("/api/cards", json=body).status_code == 422, missing
    assert depts.post("/api/cards", json={"name": "x", "hired_on": "2024-01-01", "department": "개발팀", "position": "  "}).status_code == 422


def test_department_must_be_in_list(depts):
    r = depts.post("/api/cards", json={"name": "x", "hired_on": "2024-01-01", "department": "없는팀", "position": "사원"})
    assert r.status_code == 400 and "부서 목록" in r.json()["detail"]


def test_applicant_fields_removed(depts):
    c = make_card(
        depts,
        apply_channel="사람인",
        applied_on="2024-01-01",
        folder_id=1,
        github_url="https://github.com/x",
        resident_no="900101-1234567",
        photo="x",
    )
    for k in ("apply_channel", "applied_on", "folder_id", "github_url", "gap", "hold_reason", "resident_no", "photo"):
        assert k not in c


def test_optional_history_and_gender(depts):
    c = make_card(
        depts,
        gender="여",
        educations=[{"school": "가상대학교", "major": "컴퓨터공학", "graduated_ym": "2020-02"}],
        careers=[{"company": "가상전자", "position": "연구원", "start_ym": "2020-03", "end_ym": "2023-12"}],
        memo="메모",
    )
    assert c["gender"] == "여" and c["memo"] == "메모"
    assert c["educations"][0]["school"] == "가상대학교"
    assert c["careers"][0]["company"] == "가상전자"


def test_employee_no_unique(depts):
    make_card(depts, employee_no="E-1")
    r = depts.post("/api/cards", json={"name": "y", "hired_on": "2024-01-01", "department": "개발팀", "position": "사원", "employee_no": "E-1"})
    assert r.status_code == 409


def test_sensitive_fields_encrypted(depts, db):
    c = make_card(depts, email="kim@corp.test", phone="010-1111-2222", memo="비밀 메모")
    row = db.execute(text("select email_enc, phone_enc, memo_enc from cards where id=:i"), {"i": c["id"]}).one()
    for v in row:
        assert v and "kim" not in v and "010" not in v and "비밀" not in v


def test_update_basic_info(depts):
    c = make_card(depts)
    r = depts.put(f"/api/cards/{c['id']}", json={"name": "김수정", "employee_no": "E-9", "phone": "010-9999-0000"})
    assert r.status_code == 200
    assert r.json()["name"] == "김수정" and r.json()["department"] == "개발팀"


# ---------------------------------------------------------------- 상태 전환


def test_leave_requires_date_and_reason(depts):
    c = make_card(depts)
    r = depts.post(f"/api/cards/{c['id']}/status", json={"to": "left"})
    assert r.status_code == 400
    r = depts.post(f"/api/cards/{c['id']}/status", json={"to": "left", "left_on": "2024-01-01", "exit_reason": "voluntary"})
    assert r.status_code == 400  # 입사일 이전
    r = depts.post(f"/api/cards/{c['id']}/status", json={"to": "left", "left_on": "2025-06-30", "exit_reason": "voluntary", "exit_memo": "이직"})
    assert r.status_code == 200
    out = r.json()
    assert out["status"] == "left" and out["allowed_transitions"] == ["employed"]
    assert out["employments"][0]["left_on"] == "2025-06-30"


def test_old_applicant_statuses_rejected(depts):
    c = make_card(depts)
    for st in ("applying", "on_hold", "rejected"):
        assert depts.post(f"/api/cards/{c['id']}/status", json={"to": st}).status_code == 422


def test_rehire_keeps_previous_period(depts):
    c = make_card(depts)
    depts.post(f"/api/cards/{c['id']}/status", json={"to": "left", "left_on": "2025-01-31", "exit_reason": "contract_end"})
    r = depts.post(f"/api/cards/{c['id']}/status", json={"to": "employed", "hired_on": "2025-06-01"})
    assert r.status_code == 400  # 부서·보직 필수
    r = depts.post(f"/api/cards/{c['id']}/status", json={"to": "employed", "hired_on": "2025-01-15", "department": "영업팀", "position": "대리"})
    assert r.status_code == 400  # 이전 퇴사일 이전
    r = depts.post(f"/api/cards/{c['id']}/status", json={"to": "employed", "hired_on": "2025-06-01", "department": "영업팀", "position": "대리"})
    assert r.status_code == 200
    out = r.json()
    assert out["status"] == "employed" and len(out["employments"]) == 2
    assert out["employments"][0]["hired_on"] == "2025-06-01" and out["employments"][1]["left_on"] == "2025-01-31"
    assert out["department"] == "영업팀"
    titles = [e["title"] for e in depts.get(f"/api/cards/{c['id']}/events").json()]
    assert "상태 변경: 퇴사 → 재직" in titles and "상태 변경: 재직 → 퇴사" in titles


def test_assignment_history(depts, db):
    c = make_card(depts)
    r = depts.post(f"/api/cards/{c['id']}/assignment", json={"department": "영업팀", "position": "대리", "effective_on": "2025-01-01"})
    assert r.status_code == 200
    a = r.json()["assignments"]
    assert [(x["department"], x["position"]) for x in a] == [("영업팀", "대리"), ("개발팀", "사원")]
    assert a[0]["changed_by"] == "관리자1"
    assert depts.post(f"/api/cards/{c['id']}/assignment", json={"department": "영업팀", "position": "대리"}).status_code == 400
    depts.post(f"/api/cards/{c['id']}/status", json={"to": "left", "left_on": "2025-06-30", "exit_reason": "voluntary"})
    assert depts.post(f"/api/cards/{c['id']}/assignment", json={"department": "개발팀", "position": "과장"}).status_code == 400


# ---------------------------------------------------------------- 부서 목록


def test_department_rename_keeps_history(depts, db):
    c = make_card(depts)
    dept = next(d for d in depts.get("/api/departments").json() if d["name"] == "개발팀")
    assert dept["card_count"] == 1
    r = depts.patch(f"/api/departments/{dept['id']}", json={"name": "플랫폼팀"})
    assert r.status_code == 200
    card = depts.get(f"/api/cards/{c['id']}").json()
    assert card["department"] == "플랫폼팀"
    # 지난 이력은 당시 이름 그대로
    assert card["assignments"][0]["department"] == "개발팀"


def test_department_unique_inactive_delete(depts):
    assert depts.post("/api/departments", json={"name": "개발팀"}).status_code == 409
    c = make_card(depts)
    dept = {d["name"]: d for d in depts.get("/api/departments").json()}
    assert depts.delete(f"/api/departments/{dept['개발팀']['id']}").status_code == 400
    assert depts.delete(f"/api/departments/{dept['경영지원팀']['id']}").status_code == 204
    # 사용 안 함 부서에는 새로 배정할 수 없다
    depts.patch(f"/api/departments/{dept['영업팀']['id']}", json={"name": "영업팀", "active": False})
    assert depts.post(f"/api/cards/{c['id']}/assignment", json={"department": "영업팀", "position": "사원"}).status_code == 400
    # 현재 부서가 사용 안 함이어도 보직만 바꾸는 것은 허용
    depts.patch(f"/api/departments/{dept['개발팀']['id']}", json={"name": "개발팀", "active": False})
    assert depts.post(f"/api/cards/{c['id']}/assignment", json={"department": "개발팀", "position": "대리"}).status_code == 200


def test_department_order(depts):
    ids = [d["id"] for d in depts.get("/api/departments").json()]
    r = depts.post("/api/departments/order", json={"ids": list(reversed(ids))})
    assert [d["id"] for d in r.json()] == list(reversed(ids))


# ---------------------------------------------------------------- 목록·검색


def test_list_search_filter_sort(depts):
    make_card(depts, name="김가상", employee_no="E-100", hired_on="2023-01-02")
    make_card(depts, name="이가상", department="영업팀", hired_on="2024-05-01")
    c3 = make_card(depts, name="박가상", hired_on="2022-07-01")
    depts.post(f"/api/cards/{c3['id']}/status", json={"to": "left", "left_on": "2025-01-31", "exit_reason": "voluntary"})

    names = lambda r: [i["name"] for i in r.json()["items"]]  # noqa: E731
    assert names(depts.get("/api/cards", params={"q": "E-100"})) == ["김가상"]
    assert names(depts.get("/api/cards", params={"q": "영업"})) == ["이가상"]
    assert names(depts.get("/api/cards", params={"q": "이가"})) == ["이가상"]
    assert set(names(depts.get("/api/cards", params={"status": "employed"}))) == {"김가상", "이가상"}
    assert names(depts.get("/api/cards", params={"department": "영업팀"})) == ["이가상"]
    assert names(depts.get("/api/cards", params={"sort": "hired_on", "order": "desc"})) == ["이가상", "김가상", "박가상"]
    assert names(depts.get("/api/cards", params={"sort": "name"})) == ["김가상", "박가상", "이가상"]
    item = depts.get("/api/cards", params={"q": "김"}).json()["items"][0]
    assert set(item) >= {"name", "employee_no", "status", "department", "position", "hired_on", "latest_grade"}
    assert item["salary"] is None  # 연봉 열은 기본으로 숨김


def test_page_size_50(depts):
    for i in range(52):
        make_card(depts, name=f"직원{i:02d}")
    r = depts.get("/api/cards").json()
    assert r["total"] == 52 and len(r["items"]) == 50
    assert len(depts.get("/api/cards", params={"page": 2}).json()["items"]) == 2


def test_legacy_user_cannot_access_cards(client, db):
    make_user(db, "u@corp.test")
    login(client, "u@corp.test")
    assert client.get("/api/cards").status_code == 403
    assert client.get("/api/departments").status_code == 403


# ---------------------------------------------------------------- 이벤트·휴지통


def test_event_edit_delete_restore(depts):
    c = make_card(depts)
    ev = depts.post(f"/api/cards/{c['id']}/events", json={"occurred_on": "2025-02-01", "title": "교육 이수", "content": "보안 교육"}).json()
    r = depts.patch(f"/api/events/{ev['id']}", json={"occurred_on": "2025-02-02", "title": "교육 이수(수정)", "content": None})
    assert r.json()["revisions"][0]["title"] == "교육 이수"
    depts.delete(f"/api/events/{ev['id']}")
    assert ev["id"] not in [e["id"] for e in depts.get(f"/api/cards/{c['id']}/events").json()]
    trash = depts.get("/api/trash/events").json()
    assert trash[0]["card_name"] == "김가상"
    depts.post(f"/api/events/{ev['id']}/restore")
    assert ev["id"] in [e["id"] for e in depts.get(f"/api/cards/{c['id']}/events").json()]


def test_system_event_cannot_be_changed(depts):
    c = make_card(depts)
    sys_ev = depts.get(f"/api/cards/{c['id']}/events").json()[0]
    assert depts.delete(f"/api/events/{sys_ev['id']}").status_code == 403
    assert depts.patch(f"/api/events/{sys_ev['id']}", json={"occurred_on": "2025-01-01", "title": "x"}).status_code == 403


# ---------------------------------------------------------------- 수동 삭제(spec 2장)


def _age_card(db, card_id, days):
    card = db.get(Card, card_id)
    card.created_at = timeutil.utcnow() - timedelta(days=days)
    db.commit()


def test_new_card_without_records_can_be_deleted(depts, db):
    c = make_card(depts)
    assert c["deletable"] is True
    assert depts.post(f"/api/cards/{c['id']}/delete", json={"confirm_name": "다른이름"}).status_code == 400
    assert depts.post(f"/api/cards/{c['id']}/delete", json={"confirm_name": "김가상"}).status_code == 204
    assert depts.get(f"/api/cards/{c['id']}").status_code == 404
    log = db.execute(text("select card_id, reason from disposal_logs")).one()
    assert log.card_id == c["id"] and "김가상" not in log.reason


def test_old_employed_card_cannot_be_deleted(depts, db):
    c = make_card(depts)
    _age_card(db, c["id"], 8)
    out = depts.get(f"/api/cards/{c['id']}").json()
    assert out["deletable"] is False and "3년" in out["delete_blocked_reason"]
    assert depts.post(f"/api/cards/{c['id']}/delete", json={"confirm_name": "김가상"}).status_code == 400


def test_left_card_deletable_after_three_years(depts, db):
    c = make_card(depts, hired_on="2018-01-02")
    _age_card(db, c["id"], 3000)
    today = timeutil.today()
    left = today.replace(year=today.year - 3) + timedelta(days=1)
    depts.post(f"/api/cards/{c['id']}/status", json={"to": "left", "left_on": left.isoformat(), "exit_reason": "voluntary"})
    out = depts.get(f"/api/cards/{c['id']}").json()
    assert out["deletable"] is False and (left.replace(year=left.year + 3)).isoformat() in out["delete_blocked_reason"]
    # 하루 더 지난 퇴사일이면 삭제 가능
    from app.card.models import CardEmployment

    emp = db.scalar(select(CardEmployment).where(CardEmployment.card_id == c["id"]))
    emp.left_on = left - timedelta(days=1)
    db.commit()
    assert depts.get(f"/api/cards/{c['id']}").json()["deletable"] is True
    assert depts.post(f"/api/cards/{c['id']}/delete", json={"confirm_name": "김가상"}).status_code == 204
    assert db.scalar(select(CardAssignment).where(CardAssignment.card_id == c["id"])) is None
