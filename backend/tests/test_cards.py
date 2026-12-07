"""2단계 인사카드 기본: 카드 생성·수정, 상태 전환, 폴더, 목록·검색, 수동 삭제.

모든 데이터는 가상의 샘플이다.
"""
from sqlalchemy import select, text

from app.card.models import Card, CardEvent, DisposalLog
from tests.conftest import login, make_user


def sample(name="김가상", **kw):
    data = {
        "name": name,
        "email": f"{name}@example.test",
        "phone": "010-0000-1234",
        "apply_channel": "채용 사이트",
        "applied_on": "2026-11-20",
        "gender": "여",
        "github_url": "https://github.com/example",
        "educations": [
            {"school": "가상대학교", "major": "컴퓨터공학", "gpa": "3.8", "gpa_max": "4.5", "start_ym": "2017-03", "graduated_ym": "2021-02"}
        ],
        "activities": [{"kind": "training", "name": "가상 부트캠프", "start_ym": "2021-03", "end_ym": "2021-08"}],
        "careers": [
            {"company": "예시소프트", "position": "백엔드 개발자", "start_ym": "2021-09", "end_ym": "2023-12", "duties": "API 개발"},
            {"company": "샘플테크", "position": "개발자", "start_ym": "2024-06", "is_current": True},
        ],
        "projects": [{"name": "주문관리시스템", "summary": "주문 처리 자동화"}],
    }
    data.update(kw)
    return data


def create(client, **kw):
    r = client.post("/api/cards", json=sample(**kw))
    assert r.status_code == 201, r.text
    return r.json()


def to_status(client, card_id, to, **kw):
    return client.post(f"/api/cards/{card_id}/status", json={"to": to, **kw})


def hire(client, card_id, hired_on="2026-12-01", department="개발팀", position="백엔드"):
    r = to_status(client, card_id, "employed", hired_on=hired_on, department=department, position=position)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------- 생성·조회·수정 ----------------


def test_create_card_manual(admin_client):
    card = create(admin_client)
    assert card["status"] == "applying"
    assert card["email"] == "김가상@example.test" and card["phone"] == "010-0000-1234"
    # 경력은 최신순 정렬(재직 중 → 종료월 순)
    assert [c["company"] for c in card["careers"]] == ["샘플테크", "예시소프트"]
    assert card["allowed_transitions"] == ["on_hold", "rejected", "employed"]
    assert card["folder"] is None


def test_email_and_phone_encrypted_at_rest(admin_client, db):
    card = create(admin_client)
    row = db.execute(text("select email_enc, phone_enc from cards where id=:i"), {"i": card["id"]}).one()
    assert "example.test" not in row.email_enc and "1234" not in row.phone_enc


def test_prohibited_fields_are_not_stored(admin_client, db):
    """spec 3장 수집 금지 항목은 입력해도 저장되지 않는다."""
    data = sample(birth_date="1990-01-01", resident_number="900101-1234567", religion="무교", photo="x.jpg", marital_status="미혼")
    r = admin_client.post("/api/cards", json=data)
    assert r.status_code == 201
    body = r.json()
    for k in ("birth_date", "resident_number", "religion", "photo", "marital_status"):
        assert k not in body
    cols = {c.name for c in Card.__table__.columns}
    assert not cols & {"birth_date", "resident_number", "religion", "photo", "marital_status", "age"}


def test_validation(admin_client):
    assert admin_client.post("/api/cards", json={"name": " "}).status_code == 422
    assert admin_client.post("/api/cards", json=sample(email="not-an-email")).status_code == 422
    assert admin_client.post("/api/cards", json=sample(github_url="javascript:alert(1)")).status_code == 422
    bad_ym = sample(educations=[{"school": "가상고", "graduated_ym": "2020-13"}])
    assert admin_client.post("/api/cards", json=bad_ym).status_code == 422
    assert admin_client.post("/api/cards", json=sample(folder_id=999)).status_code == 404


def test_update_card_replaces_lists(admin_client):
    card = create(admin_client)
    data = sample(name="김가상", careers=[], projects=[{"name": "새 프로젝트"}])
    r = admin_client.put(f"/api/cards/{card['id']}", json=data)
    assert r.status_code == 200
    assert r.json()["careers"] == [] and r.json()["projects"][0]["name"] == "새 프로젝트"


def test_gap_override_shown(admin_client):
    card = create(admin_client, gap_override="2019년 군 복무")
    assert card["gap"]["override"] == "2019년 군 복무"


# ---------------- 상태 전환 ----------------


def test_hire_requires_date_department_position(admin_client):
    """완료 기준: 지원중 카드를 재직으로 바꾸면 입사일·부서·보직 없이는 저장되지 않는다."""
    card = create(admin_client)
    cid = card["id"]
    for missing in ("hired_on", "department", "position"):
        payload = {"hired_on": "2026-12-01", "department": "개발팀", "position": "백엔드"}
        payload.pop(missing)
        r = to_status(admin_client, cid, "employed", **payload)
        assert r.status_code == 400, missing
    # 공백만 넣어도 거부
    assert to_status(admin_client, cid, "employed", hired_on="2026-12-01", department=" ", position="백엔드").status_code == 400
    assert admin_client.get(f"/api/cards/{cid}").json()["status"] == "applying"

    after = hire(admin_client, cid)
    assert after["status"] == "employed"
    assert after["department"] == "개발팀" and after["position"] == "백엔드"
    assert after["employments"][0]["hired_on"] == "2026-12-01"


def test_allowed_and_forbidden_transitions(admin_client):
    cid = create(admin_client)["id"]
    # 보류는 사유와 재검토일 필수
    assert to_status(admin_client, cid, "on_hold", hold_reason="추후 연락").status_code == 400
    r = to_status(admin_client, cid, "on_hold", hold_reason="추후 연락", hold_review_on="2027-01-15")
    assert r.status_code == 200 and r.json()["hold_review_on"] == "2027-01-15"
    # 보류 → 재직은 불가(보류는 지원중 또는 불합격으로만)
    assert to_status(admin_client, cid, "employed", hired_on="2026-12-01", department="a", position="b").status_code == 400
    assert to_status(admin_client, cid, "rejected").status_code == 200
    # 불합격 → 재직 불가, 불합격 → 지원중(재지원) 가능
    assert to_status(admin_client, cid, "employed", hired_on="2026-12-01", department="a", position="b").status_code == 400
    r = to_status(admin_client, cid, "applying")
    assert r.status_code == 200 and r.json()["hold_reason"] is None
    # 같은 상태로는 바꿀 수 없다
    assert to_status(admin_client, cid, "applying").status_code == 400
    # 지원중 → 퇴사 불가
    assert to_status(admin_client, cid, "left", left_on="2026-12-01", exit_reason="voluntary").status_code == 400


def test_leave_requires_date_and_reason_and_rehire_keeps_history(admin_client):
    cid = create(admin_client)["id"]
    hire(admin_client, cid, hired_on="2024-03-02")
    assert to_status(admin_client, cid, "left", left_on="2026-01-31").status_code == 400
    assert to_status(admin_client, cid, "left", exit_reason="voluntary").status_code == 400
    assert to_status(admin_client, cid, "left", left_on="2024-01-01", exit_reason="voluntary").status_code == 400  # 입사일 이전
    r = to_status(admin_client, cid, "left", left_on="2026-01-31", exit_reason="voluntary", exit_memo="이직")
    assert r.status_code == 200 and r.json()["status"] == "left"
    # 재입사: 같은 카드를 다시 재직으로, 이전 재직 기간은 이력으로 남는다
    assert to_status(admin_client, cid, "employed", hired_on="2026-01-15", department="a", position="b").status_code == 400
    r = hire(admin_client, cid, hired_on="2026-11-02", department="플랫폼팀", position="리드")
    emps = r["employments"]
    assert len(emps) == 2
    assert emps[0]["hired_on"] == "2026-11-02" and emps[0]["left_on"] is None
    assert emps[1]["left_on"] == "2026-01-31" and emps[1]["exit_reason"] == "voluntary" and emps[1]["exit_memo"] == "이직"


def test_status_change_recorded_in_timeline(admin_client, admin):
    cid = create(admin_client)["id"]
    hire(admin_client, cid)
    events = admin_client.get(f"/api/cards/{cid}/events").json()
    sys_events = [e for e in events if e["kind"] == "system"]
    titles = [e["title"] for e in sys_events]
    assert "상태 변경: 지원중 → 재직" in titles and "인사카드 생성" in titles
    change = next(e for e in sys_events if e["title"].startswith("상태 변경"))
    assert change["created_by"] == admin.name
    assert change["data"] == {"from": "applying", "to": "employed"}


def test_assignment_change_history(admin_client):
    cid = create(admin_client)["id"]
    assert admin_client.post(f"/api/cards/{cid}/assignment", json={"department": "a", "position": "b"}).status_code == 400
    hire(admin_client, cid)
    r = admin_client.post(f"/api/cards/{cid}/assignment", json={"department": "플랫폼팀", "position": "리드"})
    assert r.status_code == 200
    hist = r.json()["assignments"]
    assert [(a["department"], a["position"]) for a in hist] == [("플랫폼팀", "리드"), ("개발팀", "백엔드")]


# ---------------- 폴더 ----------------


def test_folders_two_levels_and_delete_rules(admin_client):
    top = admin_client.post("/api/folders", json={"name": "2026 상반기"}).json()
    child = admin_client.post("/api/folders", json={"name": "백엔드 개발자", "parent_id": top["id"]})
    assert child.status_code == 201
    child = child.json()
    # 3단계 중첩 불가
    assert admin_client.post("/api/folders", json={"name": "x", "parent_id": child["id"]}).status_code == 400
    # 같은 위치 같은 이름 불가
    assert admin_client.post("/api/folders", json={"name": "2026 상반기"}).status_code == 409

    card = create(admin_client, folder_id=child["id"])
    assert card["folder"] == "2026 상반기 > 백엔드 개발자"
    # 카드가 있는 폴더, 하위 폴더가 있는 폴더는 삭제 불가
    assert admin_client.delete(f"/api/folders/{child['id']}").status_code == 400
    assert admin_client.delete(f"/api/folders/{top['id']}").status_code == 400

    tree = admin_client.get("/api/folders").json()
    assert tree["total"] == 1 and tree["unfiled"] == 0
    assert {f["name"]: f["card_count"] for f in tree["folders"]} == {"2026 상반기": 0, "백엔드 개발자": 1}

    # 카드를 미분류로 옮기면 삭제 가능. 이동은 타임라인에 남는다
    moved = admin_client.post(f"/api/cards/{card['id']}/move", json={"folder_id": None}).json()
    assert moved["folder"] is None
    events = admin_client.get(f"/api/cards/{card['id']}/events").json()
    assert any(e["title"] == "폴더 이동" and e["content"] == "2026 상반기 > 백엔드 개발자 → 미분류" for e in events)
    assert admin_client.delete(f"/api/folders/{child['id']}").status_code == 204
    assert admin_client.delete(f"/api/folders/{top['id']}").status_code == 204

    r = admin_client.patch("/api/folders/999", json={"name": "x"})
    assert r.status_code == 404


def test_rename_folder(admin_client):
    f = admin_client.post("/api/folders", json={"name": "임시"}).json()
    r = admin_client.patch(f"/api/folders/{f['id']}", json={"name": "2026 하반기"})
    assert r.status_code == 200 and r.json()["name"] == "2026 하반기"


# ---------------- 목록·검색 ----------------


def test_search_by_name_school_company_project(admin_client):
    """완료 기준: 이름·학교·회사·프로젝트명으로 검색된다."""
    create(admin_client, name="박샘플")
    create(
        admin_client,
        name="이예시",
        educations=[{"school": "테스트고등학교"}],
        careers=[{"company": "모의상사", "start_ym": "2020-01", "end_ym": "2022-01"}],
        projects=[{"name": "재고분석도구"}],
    )

    def names(q):
        r = admin_client.get("/api/cards", params={"q": q})
        assert r.status_code == 200
        return sorted(i["name"] for i in r.json()["items"])

    assert names("박샘") == ["박샘플"]
    assert names("가상대") == ["박샘플"]
    assert names("테스트고") == ["이예시"]
    assert names("예시소프트") == ["박샘플"]
    assert names("모의") == ["이예시"]
    assert names("주문관리") == ["박샘플"]
    assert names("재고분석") == ["이예시"]
    assert names("없는검색어") == []
    # LIKE 와일드카드는 문자 그대로 검색
    assert names("%") == []


def test_list_columns_sort_filter_and_paging(admin_client):
    f = admin_client.post("/api/folders", json={"name": "디자인"}).json()
    a = create(admin_client, name="가나다", applied_on="2026-10-01", educations=[{"school": "B대학"}], careers=[])
    b = create(admin_client, name="라마바", applied_on="2026-11-01", educations=[{"school": "A대학"}], folder_id=f["id"])
    hire(admin_client, b["id"], hired_on="2026-12-01")

    items = admin_client.get("/api/cards").json()["items"]  # 기본: 날짜 내림차순
    assert [i["name"] for i in items] == ["라마바", "가나다"]
    first = items[0]
    assert first["date"] == "2026-12-01" and first["date_kind"] == "hired"
    assert first["folder"] == "디자인" and first["school"] == "A대학" and first["recent_company"] == "샘플테크"
    assert items[1]["recent_company"] is None and items[1]["date_kind"] == "applied"

    def order(**p):
        return [i["name"] for i in admin_client.get("/api/cards", params=p).json()["items"]]

    assert order(sort="name", order="asc") == ["가나다", "라마바"]
    assert order(sort="name", order="desc") == ["라마바", "가나다"]
    assert order(sort="school", order="asc") == ["라마바", "가나다"]
    assert order(sort="status", order="asc") == ["가나다", "라마바"]
    assert order(sort="folder", order="asc") == ["라마바", "가나다"]  # 미분류(없음)는 뒤로
    assert order(sort="recent_company", order="asc") == ["라마바", "가나다"]
    assert order(status="employed") == ["라마바"]
    assert order(status="applying") == ["가나다"]
    assert order(folder_id=f["id"]) == ["라마바"]
    assert order(unfiled="true") == ["가나다"]
    assert admin_client.get("/api/cards", params={"sort": "evil"}).status_code == 422
    assert a["id"]


def test_parent_folder_lists_child_folder_cards(admin_client):
    top = admin_client.post("/api/folders", json={"name": "2026"}).json()
    child = admin_client.post("/api/folders", json={"name": "백엔드", "parent_id": top["id"]}).json()
    create(admin_client, name="하위카드", folder_id=child["id"])
    items = admin_client.get("/api/cards", params={"folder_id": top["id"]}).json()["items"]
    assert [i["name"] for i in items] == ["하위카드"]


def test_paging_50_per_page(admin_client, db):
    for i in range(51):
        db.add(Card(name=f"샘플{i:02d}", status="applying"))
    db.commit()
    p1 = admin_client.get("/api/cards", params={"sort": "name", "order": "asc"}).json()
    p2 = admin_client.get("/api/cards", params={"sort": "name", "order": "asc", "page": 2}).json()
    assert p1["total"] == 51 and p1["page_size"] == 50
    assert len(p1["items"]) == 50 and len(p2["items"]) == 1
    assert p2["items"][0]["name"] == "샘플50"


# ---------------- 수동 삭제 ----------------


def test_manual_delete_requires_exact_name_and_leaves_log_without_pii(admin_client, admin, db):
    card = create(admin_client, name="최삭제")
    cid = card["id"]
    admin_client.post(f"/api/cards/{cid}/events", json={"occurred_on": "2026-12-01", "title": "1차 면접", "content": "메모"})
    r = admin_client.post(f"/api/cards/{cid}/delete", json={"confirm_name": "최삭"})
    assert r.status_code == 400
    r = admin_client.post(f"/api/cards/{cid}/delete", json={"confirm_name": "최삭제", "reason": "applicant_request"})
    assert r.status_code == 204
    assert admin_client.get(f"/api/cards/{cid}").status_code == 404
    db.expire_all()
    assert db.scalar(select(CardEvent).where(CardEvent.card_id == cid)) is None
    log = db.scalar(select(DisposalLog).where(DisposalLog.card_id == cid))
    assert log.actor_id == admin.id and "반환" in log.reason
    assert "최삭제" not in log.reason


# ---------------- 권한 ----------------


def test_user_cannot_use_card_admin_features(client, db):
    make_user(db, "viewer@corp.test")
    login(client, "viewer@corp.test")
    # 4단계 권한 기능 전까지 사용자 목록은 비어 있다
    assert client.get("/api/cards").json()["items"] == []
    assert client.get("/api/folders").json()["folders"] == []
    assert client.post("/api/cards", json=sample()).status_code == 403
    assert client.post("/api/folders", json={"name": "x"}).status_code == 403
    assert client.get("/api/trash/events").status_code == 403


def test_requires_login(client):
    assert client.get("/api/cards").status_code == 401


def test_card_not_found(admin_client):
    assert admin_client.get("/api/cards/12345").status_code == 404
    assert admin_client.post("/api/cards/12345/status", json={"to": "rejected"}).status_code == 404
