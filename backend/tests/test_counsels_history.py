"""D단계: 연말·특별 상담, 통합 히스토리, 연도별 요약표."""
from sqlalchemy import text

from app.common import timeutil
from tests.conftest import PDF, make_card

LONG = "첫 줄\n둘째 줄\n" + "가" * 30000  # 줄바꿈 유지, 길이 제한 없음


def _ye(client, cid, year=2025, **extra):
    body = {"kind": "year_end", "year": year, "held_on": f"{year}-12-15", "counselors": "대표, 본부장", "content": LONG, **extra}
    return client.post(f"/api/cards/{cid}/counsels", json=body)


def _sp(client, cid, **extra):
    body = {"kind": "special", "held_on": "2025-06-03", "special_type": "grievance", "title": "업무 고충", "counselors": "본부장", "content": "내용", **extra}
    return client.post(f"/api/cards/{cid}/counsels", json=body)


def test_year_end_counsel_with_context(depts):
    c = make_card(depts, hired_on="2024-01-02")
    depts.put(f"/api/cards/{c['id']}/evaluations/2025", json={"grade": "A", "comment": "x", "confirm": True})
    depts.post(f"/api/cards/{c['id']}/salary-changes", json={"effective_on": "2025-01-01", "change_type": "regular", "before": 50_000_000, "after": 54_000_000})
    depts.post(f"/api/cards/{c['id']}/bonuses", json={"paid_on": "2025-12-20", "kind": "performance", "amount": 3_000_000})
    r = _ye(depts, c["id"], opinion="교육 지원 요청", follow_up="내년 교육비 지원")
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["content"] == LONG and d["opinion"] == "교육 지원 요청" and d["follow_up"] == "내년 교육비 지원"
    assert "민감 정보는 최소한으로" in d["notice"]
    ctx = d["context"]
    assert ctx["grade"] == "A" and ctx["salary_changes"][0]["raise_rate"] == 8.0 and ctx["bonus_total"] == 3_000_000
    pre = depts.get(f"/api/cards/{c['id']}/year-context/2025").json()
    assert pre["grade"] == "A"


def test_one_year_end_counsel_per_year(depts):
    c = make_card(depts, hired_on="2024-01-02")
    assert _ye(depts, c["id"]).status_code == 201
    r = _ye(depts, c["id"])
    assert r.status_code == 409 and "특별 상담" in r.json()["detail"]
    assert _ye(depts, c["id"], year=2023).status_code == 400  # 재직 전 연도
    assert depts.post(f"/api/cards/{c['id']}/counsels", json={"kind": "year_end", "held_on": "2025-12-01", "counselors": "x", "content": "x"}).status_code == 400


def test_special_counsel_required_fields_and_unlimited(depts):
    c = make_card(depts, hired_on="2024-01-02")
    assert _sp(depts, c["id"], special_type=None).status_code == 400
    assert _sp(depts, c["id"], title=None).status_code == 400
    assert _sp(depts, c["id"], special_type="health").status_code == 422
    assert _sp(depts, c["id"], counselors=" ").status_code == 422
    assert _sp(depts, c["id"], content="").status_code == 422
    for i in range(3):
        assert _sp(depts, c["id"], title=f"상담{i}").status_code == 201
    lst = depts.get(f"/api/cards/{c['id']}/counsels").json()
    assert len(lst["special"]) == 3 and lst["special"][0]["year"] == 2025
    # 목록에는 내용이 없다(상세로만 연다)
    assert "content" not in lst["special"][0]


def test_counsel_encrypted(depts, db):
    c = make_card(depts, hired_on="2024-01-02")
    _sp(depts, c["id"], title="비밀제목", content="비밀내용", follow_up="비밀조치")
    row = db.execute(text("select title_enc, content_enc, follow_up_enc from counsels")).one()
    assert all("비밀" not in v for v in row)


def test_counsel_edit_revision_trash_restore(depts):
    c = make_card(depts, hired_on="2024-01-02")
    d = _sp(depts, c["id"]).json()
    body = {"kind": "special", "held_on": "2025-06-03", "special_type": "grievance", "title": "업무 고충", "counselors": "본부장", "content": "내용 수정"}
    r = depts.put(f"/api/counsels/{d['id']}", json=body).json()
    assert r["content"] == "내용 수정" and r["revisions"][0]["content"] == "내용" and r["revisions"][0]["edited_by"] == "관리자1"
    assert len(depts.put(f"/api/counsels/{d['id']}", json=body).json()["revisions"]) == 1
    assert depts.put(f"/api/counsels/{d['id']}", json={**body, "kind": "year_end", "year": 2025}).status_code == 400
    depts.delete(f"/api/counsels/{d['id']}")
    lst = depts.get(f"/api/cards/{c['id']}/counsels").json()
    assert lst["special"] == [] and lst["deleted"][0]["id"] == d["id"]
    trash = depts.get("/api/trash/counsels").json()
    assert trash[0]["label"] == "특별 상담 · 고충" and "내용" not in str(trash)
    depts.post(f"/api/counsels/{d['id']}/restore")
    assert len(depts.get(f"/api/cards/{c['id']}/counsels").json()["special"]) == 1


def test_year_end_restore_conflict(depts):
    c = make_card(depts, hired_on="2024-01-02")
    first = _ye(depts, c["id"]).json()
    depts.delete(f"/api/counsels/{first['id']}")
    assert _ye(depts, c["id"]).status_code == 201  # 휴지통에 있는 것은 중복으로 보지 않는다
    assert depts.post(f"/api/counsels/{first['id']}/restore").status_code == 409


def test_counsel_attachment(depts):
    c = make_card(depts, hired_on="2024-01-02")
    d = _sp(depts, c["id"]).json()
    r = depts.post(f"/api/counsels/{d['id']}/files", files={"file": ("면담기록.pdf", PDF)})
    assert r.status_code == 201
    f = r.json()["files"][0]
    assert depts.get(f"/api/files/{f['id']}/content").content == PDF
    assert depts.get(f"/api/cards/{c['id']}/files").json() == []  # 입사 서류 목록에는 안 나온다
    assert depts.delete(f"/api/files/{f['id']}").status_code == 204
    assert depts.get(f"/api/counsels/{d['id']}").json()["files"] == []


def test_counsel_blocks_mistake_delete(depts):
    c = make_card(depts)
    _sp(depts, c["id"], held_on=timeutil.today().isoformat())
    assert "상담" in depts.get(f"/api/cards/{c['id']}").json()["delete_blocked_reason"]


def test_unified_history_and_filters(depts):
    c = make_card(depts, hired_on="2024-01-02")
    cid = c["id"]
    depts.put(f"/api/cards/{cid}/evaluations/2025", json={"grade": "A", "comment": "x", "confirm": True})
    depts.post(f"/api/cards/{cid}/salary-changes", json={"effective_on": "2026-01-01", "change_type": "regular", "before": 54_000_000, "after": 58_320_000, "eval_year": 2025})
    depts.post(f"/api/cards/{cid}/bonuses", json={"paid_on": "2025-12-20", "kind": "performance", "amount": 4_000_000, "eval_year": 2025})
    _ye(depts, cid)
    _sp(depts, cid)
    depts.post(f"/api/cards/{cid}/assignment", json={"department": "영업팀", "position": "대리", "effective_on": "2025-03-01"})
    depts.post(f"/api/cards/{cid}/events", json={"occurred_on": "2025-05-05", "title": "사내 교육 이수"})

    masked = [i["title"] for i in depts.get(f"/api/cards/{cid}/history").json()["items"]]
    assert "2026 정기 인상 · 2025 평가 A" in masked and "보너스(성과급) · 2025 평가 A" in masked
    assert not any("원" in t for t in masked)  # 연봉 표시 전에는 금액이 없다
    h = depts.get(f"/api/cards/{cid}/history", params={"amounts": "true"}).json()
    titles = [i["title"] for i in h["items"]]
    assert "2026 정기 인상 54,000,000 → 58,320,000원 (+8.00%) · 2025 평가 A" in titles
    assert "보너스(성과급) 4,000,000원 · 2025 평가 A" in titles
    assert any(t.startswith("2025 연말 상담") for t in titles)
    assert any(t.startswith("특별 상담[고충] 업무 고충") for t in titles)
    dates = [i["date"] for i in h["items"]]
    assert dates == sorted(dates, reverse=True)  # 날짜 최신순
    assert {"evaluation", "compensation", "counsel", "move", "other"} <= {i["category"] for i in h["items"]}

    only = lambda **p: depts.get(f"/api/cards/{cid}/history", params=p).json()["items"]  # noqa: E731
    assert {i["category"] for i in only(category="compensation")} == {"compensation"}
    assert len(only(category="counsel")) == 2
    assert [i["title"] for i in only(category="move")][0] == "부서·보직 변경"
    assert all(i["date"].startswith("2024") for i in only(year=2024))
    user_ev = next(i for i in only(category="other") if i["title"] == "사내 교육 이수")
    assert user_ev["system"] is False and user_ev["event"]["id"] == user_ev["source_id"]
    # 휴지통에 있는 기록은 히스토리에서 빠진다
    sid = next(i for i in h["items"] if i["source"] == "salary")["source_id"]
    depts.delete(f"/api/salary-changes/{sid}")
    assert all(i["source"] != "salary" for i in depts.get(f"/api/cards/{cid}/history").json()["items"])


def test_yearly_summary(depts):
    c = make_card(depts, hired_on="2023-03-02")
    cid = c["id"]
    depts.put(f"/api/cards/{cid}/evaluations/2024", json={"grade": "B", "comment": "x", "confirm": True})
    depts.put("/api/raise-guidelines/2024", json={"rates": {"B": 9}})  # 평가 연도 표는 쓰지 않는다
    depts.put("/api/raise-guidelines/2025", json={"rates": {"B": 5}})  # 인상 적용 연도 표
    depts.post(f"/api/cards/{cid}/salary-changes", json={"effective_on": "2023-03-02", "change_type": "initial", "after": 40_000_000})
    depts.post(f"/api/cards/{cid}/salary-changes", json={"effective_on": "2025-01-01", "change_type": "regular", "before": 40_000_000, "after": 42_400_000, "eval_year": 2024})
    depts.post(f"/api/cards/{cid}/bonuses", json={"paid_on": "2025-02-01", "kind": "performance", "amount": 1_000_000})
    depts.post(f"/api/cards/{cid}/bonuses", json={"paid_on": "2025-09-01", "kind": "holiday", "amount": 500_000})
    _ye(depts, cid, year=2025)
    _sp(depts, cid)
    hidden = {r["year"]: r for r in depts.get(f"/api/cards/{cid}/yearly-summary").json()}
    assert hidden[2025]["year_end_salary"] is None and hidden[2025]["bonus_total"] is None and hidden[2025]["raise_rate"] == 6.0
    rows = {r["year"]: r for r in depts.get(f"/api/cards/{cid}/yearly-summary", params={"amounts": "true"}).json()}
    this_year = timeutil.today().year
    assert sorted(rows) == list(range(2023, this_year + 1))
    assert rows[2023]["year_end_salary"] == 40_000_000 and rows[2023]["raise_rate"] is None
    assert rows[2024]["grade"] == "B" and rows[2024]["raise_rate"] == 0.0
    r25 = rows[2025]
    assert r25["year_end_salary"] == 42_400_000 and r25["raise_rate"] == 6.0
    assert r25["guideline_rate"] == 5.0 and r25["diff_pp"] == 1.0
    assert r25["bonus_total"] == 1_500_000 and r25["year_end_counsel"] == "2025-12-15" and r25["special_counsel_count"] == 1
    assert rows[2024]["bonus_total"] is None and rows[2024]["year_end_counsel"] is None
