"""A단계: 입사 서류(이력서·면접평가 등)와 첨부파일 업로드, 암호화 저장, 열람·다운로드."""
import os

from app.config import get_settings
from tests.conftest import PDF, PNG, make_card

DOCX = b"PK\x03\x04" + b"0" * 32


def _upload(client, card_id, name="이력서.pdf", data=PDF, category="onboarding", doc_type="resume"):
    form = {"category": category}
    if doc_type:
        form["doc_type"] = doc_type
    return client.post(f"/api/cards/{card_id}/files", files={"file": (name, data)}, data=form)


def _stored_path(db, file_id):
    from app.card.models import CardFile

    f = db.get(CardFile, file_id)
    return os.path.join(get_settings().upload_dir, f.stored_name)


def test_upload_resume_encrypted_and_download(depts, db):
    c = make_card(depts)
    r = _upload(depts, c["id"])
    assert r.status_code == 201, r.text
    f = r.json()
    assert f["doc_type"] == "resume" and f["previewable"] is True and f["uploaded_by"] == "관리자1"
    assert f["employment_id"] is not None
    path = _stored_path(db, f["id"])
    raw = open(path, "rb").read()
    assert not raw.startswith(b"%PDF") and PDF not in raw  # 암호화 저장
    assert "이력서" not in os.path.basename(path)  # 무작위 파일명
    d = depts.get(f"/api/files/{f['id']}/content")
    assert d.status_code == 200 and d.content == PDF
    assert d.headers["content-disposition"].startswith("attachment")
    assert d.headers["x-content-type-options"] == "nosniff"
    p = depts.get(f"/api/files/{f['id']}/content", params={"inline": "true"})
    assert p.headers["content-disposition"].startswith("inline")
    assert [x["id"] for x in depts.get(f"/api/cards/{c['id']}/files").json()] == [f["id"]]


def test_interview_evaluation_and_attachment(depts):
    c = make_card(depts)
    assert _upload(depts, c["id"], "면접평가.xlsx", DOCX, doc_type="interview").json()["doc_type"] == "interview"
    a = _upload(depts, c["id"], "근로계약서.png", PNG, category="attachment", doc_type=None).json()
    assert a["category"] == "attachment" and a["doc_type"] is None and a["employment_id"] is None


def test_docx_is_never_inline(depts):
    c = make_card(depts)
    f = _upload(depts, c["id"], "자기소개서.docx", DOCX, doc_type="cover_letter").json()
    assert f["previewable"] is False
    r = depts.get(f"/api/files/{f['id']}/content", params={"inline": "true"})
    assert r.headers["content-disposition"].startswith("attachment")


def test_rejects_bad_files(depts, monkeypatch):
    c = make_card(depts)
    assert _upload(depts, c["id"], "x.exe", b"MZ").status_code == 400
    assert _upload(depts, c["id"], "x.pdf", b"<html>").status_code == 400  # 확장자와 내용 불일치
    assert _upload(depts, c["id"], "x.pdf", b"").status_code == 400
    assert _upload(depts, c["id"], "x.pdf", PDF, doc_type=None).status_code == 400  # 서류 종류 필수
    assert _upload(depts, c["id"], "x.pdf", PDF, doc_type="photo").status_code == 400
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    r = _upload(depts, c["id"], "big.pdf", PDF + b"0" * (1024 * 1024))
    assert r.status_code == 400 and "1MB" in r.json()["detail"]


def test_max_onboarding_files(depts, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_onboarding_files", 2)
    c = make_card(depts)
    assert _upload(depts, c["id"]).status_code == 201
    assert _upload(depts, c["id"]).status_code == 201
    r = _upload(depts, c["id"])
    assert r.status_code == 400 and "최대 2개" in r.json()["detail"]
    # 첨부파일은 입사 서류 개수에 넣지 않는다
    assert _upload(depts, c["id"], category="attachment", doc_type=None).status_code == 201


def test_filename_sanitized(depts):
    c = make_card(depts)
    f = _upload(depts, c["id"], "../../etc/<x>.pdf").json()
    assert f["original_name"] == "x.pdf"


def test_rehire_resume_belongs_to_new_period(depts):
    c = make_card(depts)
    first = _upload(depts, c["id"]).json()
    depts.post(f"/api/cards/{c['id']}/status", json={"to": "left", "left_on": "2025-01-31", "exit_reason": "voluntary"})
    depts.post(f"/api/cards/{c['id']}/status", json={"to": "employed", "hired_on": "2025-06-01", "department": "개발팀", "position": "대리"})
    second = _upload(depts, c["id"]).json()
    assert first["employment_id"] != second["employment_id"]


def test_delete_file_removes_from_disk(depts, db):
    c = make_card(depts)
    f = _upload(depts, c["id"]).json()
    path = _stored_path(db, f["id"])
    assert depts.delete(f"/api/files/{f['id']}").status_code == 204
    assert not os.path.exists(path)
    assert depts.get(f"/api/files/{f['id']}/content").status_code == 404
    assert any(e["title"] == "파일 삭제" for e in depts.get(f"/api/cards/{c['id']}/events").json())


def test_card_delete_removes_files(depts, db):
    c = make_card(depts)
    f = _upload(depts, c["id"]).json()
    path = _stored_path(db, f["id"])
    assert depts.post(f"/api/cards/{c['id']}/delete", json={"confirm_name": "김가상"}).status_code == 204
    assert not os.path.exists(path)


def test_upload_requires_csrf_and_admin(client, admin):
    r = client.post("/api/cards/1/files", files={"file": ("x.pdf", PDF)}, data={"category": "onboarding"}, headers={"X-CSRF-Token": "bad"})
    assert r.status_code in (401, 403)
