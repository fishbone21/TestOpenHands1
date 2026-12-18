"""각 화면의 확장점에 감사 로그 기록을 연결한다(파일 열람, 연봉 표시, 상담 상세 열람)."""
from app.card import compensation as comp
from app.card import counsels as cs
from app.card import router as card_router
from app.card.models import EVAL_FILE_KINDS, FILE_ATTACHMENT, FILE_COUNSEL, FILE_ONBOARDING
from app.ops import audit

FILE_KIND_LABEL = {FILE_ONBOARDING: "입사 서류", FILE_ATTACHMENT: "첨부파일", FILE_COUNSEL: "상담 첨부", **EVAL_FILE_KINDS}

SALARY_VIEW_LABEL = {
    "compensation_view": "연봉·보너스 열람",
    "list_salary_shown": "목록 연봉 표시",
    "history_amounts": "히스토리 금액 표시",
    "yearly_summary_amounts": "연도별 요약 금액 표시",
}


def _file_access(db, actor, f, mode: str) -> None:
    # 파일 이름에는 개인정보가 들어 있을 수 있어 종류와 번호만 남긴다
    kind = FILE_KIND_LABEL.get(f.category, "파일")
    audit.record(
        audit.CAT_VIEW, "file_view" if mode == "preview" else "file_download",
        f"{kind} {'열람' if mode == 'preview' else '다운로드'}", user=actor, card_id=f.card_id, target=f"파일 #{f.id}",
    )


def _salary_view(db, actor, card_id, action: str) -> None:
    audit.record(audit.CAT_VIEW, "salary_view", SALARY_VIEW_LABEL.get(action, "연봉 표시"), user=actor, card_id=card_id)


def _counsel_view(db, actor, c) -> None:
    audit.record(audit.CAT_VIEW, "counsel_view", "상담 상세 열람", user=actor, card_id=c.card_id, target=f"상담 #{c.id}")


def install() -> None:
    if _file_access not in card_router.on_file_access:
        card_router.on_file_access.append(_file_access)
    if _salary_view not in comp.on_salary_view:
        comp.on_salary_view.append(_salary_view)
    if _counsel_view not in cs.on_counsel_view:
        cs.on_counsel_view.append(_counsel_view)
