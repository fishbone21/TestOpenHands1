"""B단계: 연도별 평가(자기·팀장평가 파일, 최종 등급 확정·수정 이력, 이전 버전)."""
import os
from datetime import timedelta

from sqlalchemy import text

from app.card.models import Card, CardFile
from app.common import timeutil
from app.config import get_settings
from tests.conftest import PDF, make_card

XLSX = b"PK\x03\x04" + b"x" * 20


def _put(client, card_id, year, **body):
    return client.put(f"/api/cards/{card_id}/evaluations/{year}", json=body)


def _file(client, card_id, year, kind="eval_self", name="자기평가.pdf", data=PDF, replaces_id=None):
    form = {"kind": kind}
    if replaces_id:
        form["replaces_id"] = str(replaces_id)
    return client.post(f"/api/cards/{card_id}/evaluations/{year}/files", files={"file": (name, data)}, data=form)


def test_years_from_first_hire_to_this_year(depts):
    """연도를 코드에 고정하지 않는다: 입사 연도 ~ 올해."""
    c = make_card(depts, hired_on="2022-07-01")
    this_year = timeutil.today().year
    years = depts.get(f"/api/cards/{c['id']}/evaluations").json()["years"]
    assert years[0] == this_year and years[-1] == 2022 and len(years) == this_year - 2022 + 1
    assert _put(depts, c["id"], 2021, grade="A").status_code == 400
    assert _put(depts, c["id"], this_year + 1, grade="A").status_code == 400


def test_upload_files_first_then_confirm(depts):
    c = make_card(depts, hired_on="2024-01-02")
    r = _file(depts, c["id"], 2025)
    assert r.status_code == 201, r.text
    ev = r.json()["items"][0]
    assert ev["year"] == 2025 and ev["status"] == "in_progress" and ev["grade"] is None
    assert ev["files"][0]["kind"] == "eval_self"
    r = _file(depts, c["id"], 2025, kind="eval_leader", name="팀장평가.xlsx", data=XLSX)
    _put(depts, c["id"], 2025, leader_name="박팀장")
    ev = depts.get(f"/api/cards/{c['id']}/evaluations").json()["items"][0]
    assert {f["kind"] for f in ev["files"]} == {"eval_self", "eval_leader"}
    assert ev["leader_name"] == "박팀장"

    # 확정에는 등급과 코멘트가 모두 필요
    assert _put(depts, c["id"], 2025, grade="A", confirm=True).status_code == 400
    assert _put(depts, c["id"], 2025, comment="잘함", confirm=True).status_code == 400
    r = _put(depts, c["id"], 2025, leader_name="박팀장", grade="A", comment="목표 초과 달성", confirm=True)
    ev = r.json()["items"][0]
    assert ev["status"] == "confirmed" and ev["grade"] == "A" and ev["confirmed_on"] == timeutil.today().isoformat()
    assert ev["confirmed_by"] == "관리자1"
    titles = [e["title"] for e in depts.get(f"/api/cards/{c['id']}/events").json()]
    assert "2025 평가 확정: A" in titles


def test_one_evaluation_per_year(depts, db):
    c = make_card(depts, hired_on="2024-01-02")
    _put(depts, c["id"], 2025, grade="B")
    _put(depts, c["id"], 2025, grade="C")
    assert db.execute(text("select count(*) from card_evaluations")).scalar() == 1


def test_confirmed_edit_keeps_revision(depts):
    c = make_card(depts, hired_on="2024-01-02")
    _put(depts, c["id"], 2025, grade="B", comment="보통", confirm=True)
    # 확정 후에는 등급·코멘트를 비울 수 없다
    assert _put(depts, c["id"], 2025, grade=None, comment="보통").status_code == 400
    r = _put(depts, c["id"], 2025, grade="A", comment="재검토 결과 상향")
    ev = r.json()["items"][0]
    assert ev["grade"] == "A" and ev["status"] == "confirmed"
    assert ev["revisions"][0]["grade"] == "B" and ev["revisions"][0]["comment"] == "보통"
    assert ev["revisions"][0]["edited_by"] == "관리자1"
    # 같은 값으로 저장하면 이력이 늘지 않는다
    r = _put(depts, c["id"], 2025, grade="A", comment="재검토 결과 상향")
    assert len(r.json()["items"][0]["revisions"]) == 1
    titles = [e["title"] for e in depts.get(f"/api/cards/{c['id']}/events").json()]
    assert "2025 평가 수정" in titles


def test_comment_encrypted(depts, db):
    c = make_card(depts, hired_on="2024-01-02")
    _put(depts, c["id"], 2025, grade="A", comment="비밀 코멘트", confirm=True)
    raw = db.execute(text("select comment_enc from card_evaluations")).scalar()
    assert "비밀" not in raw


def test_replace_and_delete_keep_previous_version(depts, db):
    c = make_card(depts, hired_on="2024-01-02")
    first = _file(depts, c["id"], 2025).json()["items"][0]["files"][0]
    r = _file(depts, c["id"], 2025, name="자기평가_v2.pdf", replaces_id=first["id"])
    ev = r.json()["items"][0]
    assert [f["original_name"] for f in ev["files"]] == ["자기평가_v2.pdf"]
    assert ev["previous_files"][0]["id"] == first["id"] and ev["previous_files"][0]["superseded_by"] == "관리자1"
    # 이전 버전도 열어 볼 수 있다
    assert depts.get(f"/api/files/{first['id']}/content").content == PDF
    # 삭제도 이전 버전으로
    second = ev["files"][0]
    ev = depts.post(f"/api/evaluation-files/{second['id']}/archive").json()["items"][0]
    assert ev["files"] == [] and len(ev["previous_files"]) == 2
    # 입사 서류 화면과 일반 파일 삭제 API에는 나오지 않는다
    assert depts.get(f"/api/cards/{c['id']}/files").json() == []
    assert depts.delete(f"/api/files/{second['id']}").status_code == 400
    # 이미 이전 버전인 파일은 교체 대상이 아니다
    assert _file(depts, c["id"], 2025, replaces_id=first["id"]).status_code == 400


def test_replace_must_be_same_year(depts):
    c = make_card(depts, hired_on="2024-01-02")
    f = _file(depts, c["id"], 2024).json()["items"][0]["files"][0]
    assert _file(depts, c["id"], 2025, replaces_id=f["id"]).status_code == 400


def test_bad_eval_file_rejected(depts):
    c = make_card(depts, hired_on="2024-01-02")
    assert _file(depts, c["id"], 2025, name="x.exe", data=b"MZ").status_code == 400
    r = depts.post(f"/api/cards/{c['id']}/evaluations/2025/files", files={"file": ("a.pdf", PDF)}, data={"kind": "interview"})
    assert r.status_code == 422


def test_latest_grade_in_list(depts):
    c = make_card(depts, hired_on="2023-01-02")
    _put(depts, c["id"], 2024, grade="B", comment="x", confirm=True)
    _put(depts, c["id"], 2025, grade="A", comment="x", confirm=True)
    _put(depts, c["id"], timeutil.today().year, grade="D")  # 진행중은 제외
    item = depts.get("/api/cards").json()["items"][0]
    assert (item["latest_grade"], item["latest_grade_year"]) == ("A", 2025)
    make_card(depts, name="나가상", hired_on="2024-01-02")
    names = [i["name"] for i in depts.get("/api/cards", params={"sort": "latest_grade"}).json()["items"]]
    assert names == ["김가상", "나가상"]  # 등급 없는 직원은 뒤로


def test_evaluation_blocks_mistake_delete(depts):
    c = make_card(depts, hired_on="2024-01-02")
    _file(depts, c["id"], 2025)
    out = depts.get(f"/api/cards/{c['id']}").json()
    assert out["deletable"] is False and "평가" in out["delete_blocked_reason"]


def test_card_disposal_removes_eval_files(depts, db):
    c = make_card(depts, hired_on="2015-01-02")
    f = _file(depts, c["id"], 2016).json()["items"][0]["files"][0]
    _file(depts, c["id"], 2016, replaces_id=f["id"])
    paths = [os.path.join(get_settings().upload_dir, x.stored_name) for x in db.query(CardFile).all()]
    assert len(paths) == 2 and all(os.path.exists(p) for p in paths)
    left = timeutil.today().replace(year=timeutil.today().year - 4)
    depts.post(f"/api/cards/{c['id']}/status", json={"to": "left", "left_on": left.isoformat(), "exit_reason": "voluntary"})
    card = db.get(Card, c["id"])
    card.created_at = timeutil.utcnow() - timedelta(days=4000)
    db.commit()
    assert depts.post(f"/api/cards/{c['id']}/delete", json={"confirm_name": "김가상"}).status_code == 204
    assert not any(os.path.exists(p) for p in paths)
    assert db.execute(text("select count(*) from card_evaluations")).scalar() == 0
