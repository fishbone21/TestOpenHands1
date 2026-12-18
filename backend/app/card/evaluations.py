"""연도별 평가 API(spec 4장): 자기평가·팀장평가 파일, 최종 등급 확정과 수정 이력.

- 평가는 직원·연도별로 하나. 연도 범위는 첫 입사 연도부터 올해까지(코드에 연도를 고정하지 않는다).
- 평가 파일은 관리자만 올린다. 교체·삭제한 파일은 바로 지우지 않고 "이전 버전"으로 남긴다.
- 최종 평가 코멘트는 암호화해 저장한다(spec 8장).
"""
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, BeforeValidator, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.models import User
from app.auth.sessions import require_admin
from app.card import router as card_router
from app.card.models import (
    EVAL_CONFIRMED,
    EVAL_FILE_KINDS,
    EVAL_IN_PROGRESS,
    GRADES,
    Card,
    CardEvaluation,
    CardEvaluationRevision,
    CardFile,
)
from app.card.schemas import FileOut, Text100, _strip
from app.card.service import add_system_event, register_record_check
from app.common import files as filestore
from app.common import timeutil
from app.common.crypto import decrypt, encrypt
from app.db import get_db

router = APIRouter(prefix="/api", tags=["evaluation"])

Grade = Literal[GRADES]  # type: ignore[valid-type]
Comment = Annotated[str, BeforeValidator(_strip), Field(max_length=20000)]


class EvaluationIn(BaseModel):
    leader_name: Text100 = None
    grade: Grade | None = None
    comment: Comment | None = None
    confirm: bool = False  # True면 등급·코멘트를 확정한다(확정 시 둘 다 필수)


class EvalFileOut(FileOut):
    kind: str
    superseded_at: datetime | None
    superseded_by: str | None


class EvalRevisionOut(BaseModel):
    grade: str
    comment: str
    edited_by: str | None
    edited_at: datetime


class EvaluationOut(BaseModel):
    year: int
    status: str
    leader_name: str | None
    grade: str | None
    comment: str | None
    confirmed_on: date | None
    confirmed_by: str | None
    updated_by: str | None
    updated_at: datetime
    files: list[EvalFileOut]  # 현재 파일
    previous_files: list[EvalFileOut]  # 이전 버전
    revisions: list[EvalRevisionOut]
    # 그 해의 연봉 인상률·보너스(C단계에서 채운다)
    compensation: dict | None = None


class EvaluationsOut(BaseModel):
    years: list[int]  # 입력 가능한 연도, 최신순
    items: list[EvaluationOut]


# 그 해 보상 요약을 채우는 확장점(C단계): fn(db, card, year) -> dict | None
compensation_summary: list = []


def evaluation_years(card: Card) -> list[int]:
    """입력 가능한 연도: 첫 입사 연도 ~ 올해. 퇴사자도 지난 연도는 입력할 수 있다."""
    if not card.employments:
        return []
    first = min(e.hired_on.year for e in card.employments)
    last = max(timeutil.today().year, first)
    return list(range(last, first - 1, -1))


def _check_year(card: Card, year: int) -> None:
    years = evaluation_years(card)
    if year not in years:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"평가 연도는 {years[-1]}년부터 {years[0]}년까지 입력할 수 있습니다.")


def _get_or_create(db: Session, card: Card, year: int, actor: User) -> CardEvaluation:
    ev = db.scalar(select(CardEvaluation).where(CardEvaluation.card_id == card.id, CardEvaluation.year == year))
    if ev is None:
        ev = CardEvaluation(card_id=card.id, year=year, status=EVAL_IN_PROGRESS, updated_by_id=actor.id)
        db.add(ev)
        db.flush()
    return ev


def _eval_file_out(f: CardFile, names: dict[int, str]) -> EvalFileOut:
    base = card_router.file_out(f, names)
    return EvalFileOut(
        **base.model_dump(), kind=f.category, superseded_at=f.superseded_at, superseded_by=names.get(f.superseded_by_id)
    )


def evaluations_out(db: Session, card: Card) -> EvaluationsOut:
    evs = list(db.scalars(select(CardEvaluation).where(CardEvaluation.card_id == card.id).order_by(CardEvaluation.year.desc())))
    files = list(
        db.scalars(
            select(CardFile)
            .where(CardFile.evaluation_id.in_([e.id for e in evs] or [0]))
            .order_by(CardFile.uploaded_at, CardFile.id)
        )
    )
    ids: set[int | None] = set()
    for e in evs:
        ids |= {e.updated_by_id, e.confirmed_by_id, *(r.edited_by_id for r in e.revisions)}
    for f in files:
        ids |= {f.uploaded_by_id, f.superseded_by_id}
    names = card_router.user_names(db, ids)
    items = []
    for e in evs:
        mine = [f for f in files if f.evaluation_id == e.id]
        comp = None
        for fn in compensation_summary:
            comp = fn(db, card, e.year)
        items.append(
            EvaluationOut(
                year=e.year,
                status=e.status,
                leader_name=e.leader_name,
                grade=e.grade,
                comment=decrypt(e.comment_enc) if e.comment_enc else None,
                confirmed_on=e.confirmed_on,
                confirmed_by=names.get(e.confirmed_by_id),
                updated_by=names.get(e.updated_by_id),
                updated_at=e.updated_at,
                files=[_eval_file_out(f, names) for f in mine if f.superseded_at is None],
                previous_files=[_eval_file_out(f, names) for f in reversed(mine) if f.superseded_at is not None],
                revisions=[
                    EvalRevisionOut(grade=r.grade, comment=decrypt(r.comment_enc), edited_by=names.get(r.edited_by_id), edited_at=r.edited_at)
                    for r in e.revisions
                ],
                compensation=comp,
            )
        )
    return EvaluationsOut(years=evaluation_years(card), items=items)


@router.get("/cards/{card_id}/evaluations", response_model=EvaluationsOut)
def list_evaluations(card_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return evaluations_out(db, card_router.get_card(db, card_id))


@router.put("/cards/{card_id}/evaluations/{year}", response_model=EvaluationsOut)
def save_evaluation(card_id: int, year: int, body: EvaluationIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = card_router.get_card(db, card_id)
    _check_year(card, year)
    ev = _get_or_create(db, card, year, actor)
    comment = body.comment or None
    now = timeutil.utcnow()
    ev.leader_name = body.leader_name

    if ev.status == EVAL_CONFIRMED or body.confirm:
        if not body.grade or not comment:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "확정하려면 최종 등급과 최종 평가 코멘트를 모두 입력해야 합니다.")
    if ev.status == EVAL_CONFIRMED:
        old_comment = decrypt(ev.comment_enc) if ev.comment_enc else ""
        if (ev.grade, old_comment) != (body.grade, comment):
            db.add(CardEvaluationRevision(evaluation_id=ev.id, grade=ev.grade, comment_enc=ev.comment_enc, edited_by_id=actor.id))
            detail = f"{ev.grade} → {body.grade}" if ev.grade != body.grade else "코멘트 수정"
            add_system_event(
                db, card, actor, f"{year} 평가 수정", detail, {"category": "evaluation", "year": year, "grade": body.grade}
            )
            ev.grade, ev.comment_enc = body.grade, encrypt(comment)
    else:
        ev.grade = body.grade
        ev.comment_enc = encrypt(comment) if comment else None
        if body.confirm:
            ev.status = EVAL_CONFIRMED
            ev.confirmed_on = timeutil.today()
            ev.confirmed_by_id = actor.id
            add_system_event(
                db,
                card,
                actor,
                f"{year} 평가 확정: {body.grade}",
                None,
                {"category": "evaluation", "year": year, "grade": body.grade},
            )
    ev.updated_by_id = actor.id
    ev.updated_at = now
    db.commit()
    db.expire_all()
    return evaluations_out(db, card)


@router.post("/cards/{card_id}/evaluations/{year}/files", response_model=EvaluationsOut, status_code=201)
async def upload_evaluation_file(
    card_id: int,
    year: int,
    file: UploadFile = File(...),
    kind: Literal["eval_self", "eval_leader"] = Form(...),
    replaces_id: int | None = Form(None),
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
):
    """평가 파일 추가. replaces_id를 주면 그 파일을 이전 버전으로 돌리고 새 파일로 교체한다."""
    card = card_router.get_card(db, card_id)
    _check_year(card, year)
    old = None
    if replaces_id is not None:
        old = db.get(CardFile, replaces_id)
        if old is None or old.card_id != card.id or old.evaluation_id is None or old.superseded_at is not None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "교체할 파일을 찾을 수 없습니다.")
    stored = await filestore.save_upload(file)
    ev = _get_or_create(db, card, year, actor)
    if old is not None and old.evaluation_id != ev.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "다른 연도의 파일은 교체할 수 없습니다.")
    now = timeutil.utcnow()
    if old is not None:
        old.superseded_at, old.superseded_by_id = now, actor.id
    db.add(
        CardFile(
            card_id=card.id,
            category=kind,
            evaluation_id=ev.id,
            original_name=stored.original_name,
            stored_name=stored.stored_name,
            content_type=stored.content_type,
            size=stored.size,
            uploaded_by_id=actor.id,
        )
    )
    ev.updated_by_id, ev.updated_at = actor.id, now
    db.commit()
    db.expire_all()
    return evaluations_out(db, card)


@router.post("/evaluation-files/{file_id}/archive", response_model=EvaluationsOut)
def archive_evaluation_file(file_id: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """평가 파일 삭제: 실제로 지우지 않고 이전 버전으로 남긴다(카드 파기 때 함께 지운다)."""
    f = db.get(CardFile, file_id)
    if f is None or f.category not in EVAL_FILE_KINDS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "평가 파일을 찾을 수 없습니다.")
    card = card_router.get_card(db, f.card_id)
    if f.superseded_at is None:
        f.superseded_at, f.superseded_by_id = timeutil.utcnow(), actor.id
        db.commit()
    db.expire_all()
    return evaluations_out(db, card)


# ---------------------------------------------------------------- 다른 모듈과의 연결


def _has_evaluation(db: Session, card: Card) -> str | None:
    n = db.scalar(select(func.count()).select_from(CardEvaluation).where(CardEvaluation.card_id == card.id))
    return "평가" if n else None


register_record_check(_has_evaluation)


def _latest_grade_cols():
    """목록의 '최근 등급' 열: 확정된 평가 중 가장 최근 연도."""
    base = (
        select(CardEvaluation.grade, CardEvaluation.year)
        .where(CardEvaluation.card_id == Card.id, CardEvaluation.status == EVAL_CONFIRMED)
        .order_by(CardEvaluation.year.desc())
        .limit(1)
        .correlate(Card)
    )
    grade = base.with_only_columns(CardEvaluation.grade).scalar_subquery()
    year = base.with_only_columns(CardEvaluation.year).scalar_subquery()
    return grade, year


card_router.list_extras["grade"] = _latest_grade_cols
