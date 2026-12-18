"""C단계: 연봉 변경·보너스 기록, 인상률, 권장 인상률 비교, 휴지통, 목록 연봉 열."""
from datetime import timedelta

from sqlalchemy import text

from app.common import timeutil
from tests.conftest import make_card


def _sal(client, cid, **body):
    return client.post(f"/api/cards/{cid}/salary-changes", json=body)


def _bonus(client, cid, **body):
    return client.post(f"/api/cards/{cid}/bonuses", json=body)


def _confirm(client, cid, year, grade):
    r = client.put(f"/api/cards/{cid}/evaluations/{year}", json={"grade": grade, "comment": "평가", "confirm": True})
    assert r.status_code == 200, r.text


def test_raise_rate_and_current_salary(depts):
    c = make_card(depts, hired_on="2024-03-02")
    r = _sal(depts, c["id"], effective_on="2024-03-02", change_type="initial", after=50_000_000, before=123)
    assert r.status_code == 201, r.text
    first = r.json()["salary_changes"][0]
    assert first["before"] is None and first["raise_rate"] is None  # 최초 연봉은 변경 전 없음
    r = _sal(depts, c["id"], effective_on="2025-01-01", change_type="regular", before=50_000_000, after=54_000_000)
    out = r.json()
    assert out["salary_changes"][0]["raise_rate"] == 8.0
    assert out["current_salary"] == 54_000_000 and out["current_since"] == "2025-01-01"
    # 소수 둘째 자리 반올림: 54,000,000 → 55,555,555 = 2.8806…% → 2.88
    r = _sal(depts, c["id"], effective_on="2025-07-01", change_type="special", before=54_000_000, after=55_555_555)
    assert r.json()["salary_changes"][0]["raise_rate"] == 2.88


def test_before_required_unless_initial(depts):
    c = make_card(depts)
    assert _sal(depts, c["id"], effective_on="2025-01-01", change_type="regular", after=1).status_code == 400
    assert _sal(depts, c["id"], effective_on="2025-01-01", change_type="regular", before=0, after=1).status_code == 400
    assert _sal(depts, c["id"], effective_on="2025-01-01", change_type="regular", before=-1, after=1).status_code == 422
    assert _sal(depts, c["id"], effective_on="2025-01-01", change_type="raise", before=1, after=1).status_code == 422
    assert _sal(depts, c["id"], effective_on="2025-01-01", change_type="initial", after=1.5).status_code == 422


def test_future_salary_is_scheduled(depts):
    c = make_card(depts, hired_on="2024-03-02")
    _sal(depts, c["id"], effective_on="2024-03-02", change_type="initial", after=40_000_000)
    future = (timeutil.today() + timedelta(days=30)).isoformat()
    out = _sal(depts, c["id"], effective_on=future, change_type="promotion", before=40_000_000, after=44_000_000).json()
    assert out["current_salary"] == 40_000_000  # 미래 적용일은 현재 연봉이 아니다
    assert out["scheduled"]["after"] == 44_000_000 and out["salary_changes"][0]["scheduled"] is True


def test_decrease_negative_rate(depts):
    c = make_card(depts)
    out = _sal(depts, c["id"], effective_on="2025-01-01", change_type="decrease", before=50_000_000, after=45_000_000).json()
    assert out["salary_changes"][0]["raise_rate"] == -10.0


def test_guideline_comparison(depts):
    c = make_card(depts, hired_on="2023-01-02")
    _confirm(depts, c["id"], 2024, "A")
    # 권장 인상률은 인상이 적용되는 연도의 표를 쓴다(2024 평가 → 2025 인상이면 2025년 표)
    assert depts.put("/api/raise-guidelines/2024", json={"rates": {"A": 5}}).status_code == 200
    assert depts.put("/api/raise-guidelines/2025", json={"rates": {"A": 8, "B": 5, "C": 3, "D": 0}}).status_code == 200
    guide = depts.get(f"/api/cards/{c['id']}/raise-guide", params={"eval_year": 2024, "apply_year": 2025}).json()
    assert guide == {"eval_year": 2024, "apply_year": 2025, "grade": "A", "rate": 8.0, "table_year": 2025}
    # 적용 연도를 안 주면 평가 다음 해로 본다
    assert depts.get(f"/api/cards/{c['id']}/raise-guide", params={"eval_year": 2024}).json()["table_year"] == 2025
    out = _sal(depts, c["id"], effective_on="2025-01-01", change_type="regular", before=54_000_000, after=58_860_000, eval_year=2024).json()
    s = out["salary_changes"][0]
    assert s["raise_rate"] == 9.0 and s["eval_grade"] == "A"
    assert s["guideline_rate"] == 8.0 and s["guideline_amount"] == 58_320_000
    assert s["diff_pp"] == 1.0  # 권장 대비 +1%p
    # 자동으로 금액을 채우지 않는다: 실제 금액은 입력한 그대로
    assert s["after"] == 58_860_000


def test_guideline_falls_back_to_latest_earlier_year(depts):
    c = make_card(depts, hired_on="2023-01-02")
    _confirm(depts, c["id"], 2025, "B")
    depts.put("/api/raise-guidelines/2023", json={"rates": {"B": 4}})
    depts.put("/api/raise-guidelines/2024", json={"rates": {"B": 5}})
    g = depts.get(f"/api/cards/{c['id']}/raise-guide", params={"eval_year": 2025, "apply_year": 2026}).json()
    assert (g["rate"], g["table_year"]) == (5.0, 2024)
    # 이전 연도 표가 없으면 가장 최근 표
    _confirm(depts, c["id"], 2023, "B")
    depts.put("/api/raise-guidelines/2023", json={"rates": {"B": None}})
    g = depts.get(f"/api/cards/{c['id']}/raise-guide", params={"eval_year": 2023, "apply_year": 2023}).json()
    assert (g["rate"], g["table_year"]) == (5.0, 2024)


def test_guideline_revisions(depts):
    depts.put("/api/raise-guidelines/2025", json={"rates": {"A": 7, "B": 4}})
    out = depts.put("/api/raise-guidelines/2025", json={"rates": {"A": 7.5, "B": 4}}).json()
    assert out["years"][0] == {"year": 2025, "rates": {"A": 7.5, "B": 4.0, "C": None, "D": None}}
    rev = out["revisions"][0]
    assert (rev["grade"], rev["old_rate"], rev["new_rate"], rev["edited_by"]) == ("A", 7.0, 7.5, "관리자1")
    assert len(out["revisions"]) == 3  # A 신규, B 신규, A 변경


def test_unconfirmed_grade_not_used(depts):
    c = make_card(depts, hired_on="2023-01-02")
    depts.put(f"/api/cards/{c['id']}/evaluations/2024", json={"grade": "A"})  # 진행중
    depts.put("/api/raise-guidelines/2024", json={"rates": {"A": 8}})
    out = _sal(depts, c["id"], effective_on="2025-01-01", change_type="regular", before=1_000, after=1_100, eval_year=2024).json()
    assert out["salary_changes"][0]["eval_grade"] is None and out["salary_changes"][0]["guideline_rate"] is None


def test_eval_year_must_be_in_employment(depts):
    c = make_card(depts, hired_on="2024-03-02")
    assert _sal(depts, c["id"], effective_on="2025-01-01", change_type="initial", after=1, eval_year=2020).status_code == 400
    assert _bonus(depts, c["id"], paid_on="2025-01-01", kind="performance", amount=1, eval_year=2020).status_code == 400


def test_bonus_yearly_total_and_ratio(depts):
    c = make_card(depts, hired_on="2023-01-02")
    _sal(depts, c["id"], effective_on="2023-01-02", change_type="initial", after=50_000_000)
    _sal(depts, c["id"], effective_on="2025-01-01", change_type="regular", before=50_000_000, after=60_000_000)
    _bonus(depts, c["id"], paid_on="2024-09-15", kind="holiday", amount=1_000_000)
    _bonus(depts, c["id"], paid_on="2024-12-20", kind="performance", amount=4_000_000)
    out = _bonus(depts, c["id"], paid_on="2025-02-01", kind="special", amount=3_000_000, memo="프로젝트 보상").json()
    years = {y["year"]: y for y in out["bonus_by_year"]}
    assert years[2024] == {"year": 2024, "total": 5_000_000, "year_end_salary": 50_000_000, "ratio": 10.0}
    assert years[2025]["year_end_salary"] == 60_000_000 and years[2025]["ratio"] == 5.0
    assert out["bonuses"][0]["memo"] == "프로젝트 보상"


def test_amounts_encrypted(depts, db):
    c = make_card(depts)
    _sal(depts, c["id"], effective_on="2025-01-01", change_type="initial", after=51_234_567, memo="비밀메모")
    _bonus(depts, c["id"], paid_on="2025-01-01", kind="performance", amount=7_654_321)
    row = db.execute(text("select after_enc, memo_enc from salary_changes")).one()
    assert "51234567" not in row.after_enc and "비밀" not in row.memo_enc
    assert "7654321" not in db.execute(text("select amount_enc from bonuses")).scalar()


def test_edit_keeps_revision_and_trash_restore(depts):
    c = make_card(depts)
    out = _sal(depts, c["id"], effective_on="2025-01-01", change_type="initial", after=50_000_000).json()
    sid = out["salary_changes"][0]["id"]
    body = {"effective_on": "2025-01-01", "change_type": "initial", "after": 52_000_000, "memo": "오타 수정"}
    out = depts.put(f"/api/salary-changes/{sid}", json=body).json()
    s = out["salary_changes"][0]
    assert s["after"] == 52_000_000 and s["updated_by"] == "관리자1"
    assert s["revisions"][0]["after"] == 50_000_000 and s["revisions"][0]["edited_by"] == "관리자1"
    # 같은 값 저장은 이력 없음
    assert len(depts.put(f"/api/salary-changes/{sid}", json=body).json()["salary_changes"][0]["revisions"]) == 1

    out = depts.delete(f"/api/salary-changes/{sid}").json()
    assert out["salary_changes"] == [] and out["current_salary"] is None
    assert out["deleted_salary_changes"][0]["id"] == sid
    trash = depts.get("/api/trash/compensation").json()
    assert trash[0]["kind"] == "salary" and trash[0]["card_name"] == "김가상" and "52000000" not in str(trash)
    assert depts.put(f"/api/salary-changes/{sid}", json=body).status_code == 400
    out = depts.post(f"/api/salary-changes/{sid}/restore").json()
    assert out["current_salary"] == 52_000_000

    b = _bonus(depts, c["id"], paid_on="2025-03-01", kind="holiday", amount=500_000).json()["bonuses"][0]
    out = depts.put(f"/api/bonuses/{b['id']}", json={"paid_on": "2025-03-01", "kind": "holiday", "amount": 600_000}).json()
    assert out["bonuses"][0]["revisions"][0]["amount"] == 500_000
    depts.delete(f"/api/bonuses/{b['id']}")
    assert depts.get(f"/api/cards/{c['id']}/compensation").json()["bonus_by_year"] == []
    depts.post(f"/api/bonuses/{b['id']}/restore")
    assert depts.get(f"/api/cards/{c['id']}/compensation").json()["bonus_by_year"][0]["total"] == 600_000


def test_evaluation_shows_that_years_compensation(depts):
    c = make_card(depts, hired_on="2023-01-02")
    _confirm(depts, c["id"], 2024, "A")
    _sal(depts, c["id"], effective_on="2025-01-01", change_type="regular", before=50_000_000, after=54_000_000, eval_year=2024)
    _bonus(depts, c["id"], paid_on="2025-01-10", kind="performance", amount=2_000_000, eval_year=2024)
    ev = next(e for e in depts.get(f"/api/cards/{c['id']}/evaluations").json()["items"] if e["year"] == 2024)
    assert ev["compensation"]["raise_rate"] == 8.0 and ev["compensation"]["bonus_total"] == 2_000_000


def test_list_salary_hidden_by_default_and_sortable(depts):
    a = make_card(depts, name="가가상")
    b = make_card(depts, name="나가상")
    make_card(depts, name="다가상")
    _sal(depts, a["id"], effective_on="2025-01-01", change_type="initial", after=40_000_000)
    _sal(depts, b["id"], effective_on="2025-01-01", change_type="initial", after=60_000_000)
    items = depts.get("/api/cards").json()["items"]
    assert all(i["salary"] is None for i in items)
    r = depts.get("/api/cards", params={"show_salary": "true", "sort": "salary", "order": "desc"}).json()["items"]
    assert [(i["name"], i["salary"]) for i in r] == [("나가상", 60_000_000), ("가가상", 40_000_000), ("다가상", None)]
    r = depts.get("/api/cards", params={"show_salary": "true", "sort": "salary", "order": "asc"}).json()["items"]
    assert [i["name"] for i in r] == ["가가상", "나가상", "다가상"]


def test_compensation_blocks_mistake_delete(depts):
    c = make_card(depts)
    _bonus(depts, c["id"], paid_on="2025-01-01", kind="holiday", amount=1)
    out = depts.get(f"/api/cards/{c['id']}").json()
    assert out["deletable"] is False and "연봉·보너스" in out["delete_blocked_reason"]
