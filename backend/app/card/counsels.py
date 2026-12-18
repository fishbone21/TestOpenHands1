"""상담 기록 API(spec 6장): 연말 상담·특별 상담.

- 제목·상담 내용·직원 의견·후속 조치는 암호화해 저장한다(spec 8장).
- 목록은 날짜·종류·상담자만 돌려주고, 내용은 상세 조회로만 연다(상세 열람은 감사 로그 대상, E단계).
- 수정은 이전 내용을 이력으로 남기고, 삭제는 휴지통으로 옮긴다(복구 가능).
- 연말 상담은 한 연도에 하나. 같은 해 추가 상담은 특별 상담으로 남긴다.
"""
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, BeforeValidator, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.models import User
from app.auth.sessions import require_admin
from app.card import compensation as comp
from app.card import evaluations as ev_mod
from app.card import router as card_router
from app.card.models import (
    COUNSEL_SPECIAL,
    COUNSEL_YEAR_END,
    EVAL_CONFIRMED,
    FILE_COUNSEL,
    SPECIAL_TYPES,
    Card,
    CardEvaluation,
    CardFile,
    Counsel,
    CounselRevision,
)
from app.card.schemas import FileOut, RequiredUnlimited, UnlimitedText, _strip
from app.card.service import register_record_check
from app.common import files as filestore
from app.common import timeutil
from app.common.crypto import decrypt, encrypt
from app.db import get_db

router = APIRouter(prefix="/api", tags=["counsel"])

SENSITIVE_NOTICE = "상담 내용은 업무상 필요한 사실만 기록하고, 건강·가족 등 민감 정보는 최소한으로 적으십시오."

Counselors = Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=300)]
Title = Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=200)]


class CounselIn(BaseModel):
    kind: Literal["year_end", "special"]
    held_on: date
    year: int | None = Field(None, ge=1900, le=3000)  # 연말 상담 연도(필수). 특별 상담은 상담일의 연도
    special_type: Literal[tuple(SPECIAL_TYPES)] | None = None  # type: ignore[valid-type]
    title: Title | None = None
    counselors: Counselors  # 여러 명이면 쉼표로 구분
    content: RequiredUnlimited
    opinion: UnlimitedText = None
    follow_up: UnlimitedText = None


class CounselSummary(BaseModel):
    id: int
    kind: str
    year: int
    held_on: date
    special_type: str | None
    title: str | None
    counselors: str
    file_count: int
    created_by: str | None
    created_at: datetime
    updated_at: datetime | None
    deleted_at: datetime | None


class CounselRevisionOut(BaseModel):
    held_on: date
    year: int
    special_type: str | None
    title: str | None
    counselors: str
    content: str
    opinion: str | None
    follow_up: str | None
    edited_by: str | None
    edited_at: datetime


class YearContext(BaseModel):
    """연말 상담 화면에 함께 보여 줄 그 해의 평가·연봉·보너스."""

    year: int
    grade: str | None
    evaluation_status: str | None
    salary_changes: list[dict]  # 그 해 적용된 연봉 변경(적용일·구분·전·후·인상률)
    bonuses: list[dict]  # 그 해 지급된 보너스(지급일·구분·금액)
    bonus_total: int | None


class CounselDetail(CounselSummary):
    content: str
    opinion: str | None
    follow_up: str | None
    updated_by: str | None
    files: list[FileOut]
    revisions: list[CounselRevisionOut]
    context: YearContext | None
    notice: str = SENSITIVE_NOTICE


class CounselList(BaseModel):
    notice: str = SENSITIVE_NOTICE
    year_end: list[CounselSummary]
    special: list[CounselSummary]
    deleted: list[CounselSummary]


def _dec(v: str | None) -> str | None:
    return decrypt(v) if v else None


def _get(db: Session, cid: int) -> Counsel:
    c = db.get(Counsel, cid)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "상담 기록을 찾을 수 없습니다.")
    return c


def _summary(c: Counsel, names: dict[int, str], file_count: int) -> CounselSummary:
    return CounselSummary(
        id=c.id,
        kind=c.kind,
        year=c.year,
        held_on=c.held_on,
        special_type=c.special_type,
        title=_dec(c.title_enc),
        counselors=c.counselors,
        file_count=file_count,
        created_by=names.get(c.created_by_id),
        created_at=c.created_at,
        updated_at=c.updated_at,
        deleted_at=c.deleted_at,
    )


def year_context(db: Session, card: Card, year: int) -> YearContext:
    ev = db.scalar(select(CardEvaluation).where(CardEvaluation.card_id == card.id, CardEvaluation.year == year))
    sal = [r for r in comp.active_salaries(db, card.id) if r.effective_on.year == year]
    bon = [b for b in comp.active_bonuses(db, card.id) if b.paid_on.year == year]
    amounts = [comp._won(b.amount_enc) for b in bon]
    return YearContext(
        year=year,
        grade=ev.grade if ev and ev.status == EVAL_CONFIRMED else None,
        evaluation_status=ev.status if ev else None,
        salary_changes=[
            {
                "effective_on": r.effective_on.isoformat(),
                "change_type": r.change_type,
                "before": comp._won(r.before_enc),
                "after": comp._won(r.after_enc),
                "raise_rate": comp.raise_rate(comp._won(r.before_enc), comp._won(r.after_enc)),
            }
            for r in sal
        ],
        bonuses=[{"paid_on": b.paid_on.isoformat(), "kind": b.kind, "amount": a} for b, a in zip(bon, amounts)],
        bonus_total=sum(amounts) if amounts else None,
    )


# 상담 상세 열람 감사 기록 확장점(E단계): fn(db, actor, counsel)
on_counsel_view: list = []


def detail_out(db: Session, c: Counsel, card: Card) -> CounselDetail:
    files = list(db.scalars(select(CardFile).where(CardFile.counsel_id == c.id).order_by(CardFile.uploaded_at, CardFile.id)))
    ids = {c.created_by_id, c.updated_by_id, *(r.edited_by_id for r in c.revisions), *(f.uploaded_by_id for f in files)}
    names = card_router.user_names(db, ids)
    s = _summary(c, names, len(files))
    return CounselDetail(
        **s.model_dump(),
        content=decrypt(c.content_enc),
        opinion=_dec(c.opinion_enc),
        follow_up=_dec(c.follow_up_enc),
        updated_by=names.get(c.updated_by_id),
        files=[card_router.file_out(f, names) for f in files],
        revisions=[
            CounselRevisionOut(
                held_on=r.held_on,
                year=r.year,
                special_type=r.special_type,
                title=_dec(r.title_enc),
                counselors=r.counselors,
                content=decrypt(r.content_enc),
                opinion=_dec(r.opinion_enc),
                follow_up=_dec(r.follow_up_enc),
                edited_by=names.get(r.edited_by_id),
                edited_at=r.edited_at,
            )
            for r in c.revisions
        ],
        context=year_context(db, card, c.year) if c.kind == COUNSEL_YEAR_END else None,
    )


def counsels_of(db: Session, card_id: int) -> list[Counsel]:
    return list(db.scalars(select(Counsel).where(Counsel.card_id == card_id).order_by(Counsel.held_on.desc(), Counsel.id.desc())))


@router.get("/cards/{card_id}/counsels", response_model=CounselList)
def list_counsels(card_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    card_router.get_card(db, card_id)
    rows = counsels_of(db, card_id)
    counts = dict(
        db.execute(
            select(CardFile.counsel_id, func.count()).where(CardFile.counsel_id.in_([c.id for c in rows] or [0])).group_by(CardFile.counsel_id)
        ).all()
    )
    names = card_router.user_names(db, {c.created_by_id for c in rows})
    live = [c for c in rows if c.deleted_at is None]
    return CounselList(
        year_end=[_summary(c, names, counts.get(c.id, 0)) for c in live if c.kind == COUNSEL_YEAR_END],
        special=[_summary(c, names, counts.get(c.id, 0)) for c in live if c.kind == COUNSEL_SPECIAL],
        deleted=[_summary(c, names, counts.get(c.id, 0)) for c in rows if c.deleted_at is not None],
    )


@router.get("/counsels/{cid}", response_model=CounselDetail)
def read_counsel(cid: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    c = _get(db, cid)
    card = card_router.get_card(db, c.card_id)
    for hook in on_counsel_view:
        hook(db, actor, c)
    return detail_out(db, c, card)


@router.get("/cards/{card_id}/year-context/{year}", response_model=YearContext)
def get_year_context(card_id: int, year: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """새 연말 상담을 쓸 때 그 해 평가·연봉·보너스를 함께 보여 주기 위한 조회."""
    return year_context(db, card_router.get_card(db, card_id), year)


def _validate(db: Session, card: Card, body: CounselIn, exclude_id: int | None = None) -> int:
    if body.kind == COUNSEL_YEAR_END:
        if body.year is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "연말 상담은 상담 연도를 입력해야 합니다.")
        if body.year not in ev_mod.evaluation_years(card):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "상담 연도가 재직 기간 밖입니다.")
        q = select(Counsel.id).where(
            Counsel.card_id == card.id, Counsel.kind == COUNSEL_YEAR_END, Counsel.year == body.year, Counsel.deleted_at.is_(None)
        )
        if exclude_id:
            q = q.where(Counsel.id != exclude_id)
        if db.scalar(q) is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"{body.year}년 연말 상담이 이미 있습니다. 같은 해 추가 상담은 특별 상담으로 남기세요."
            )
        return body.year
    if not body.special_type or not body.title:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "특별 상담은 유형과 제목을 입력해야 합니다.")
    return body.held_on.year


def _apply(c: Counsel, body: CounselIn, year: int) -> None:
    c.kind = body.kind
    c.year = year
    c.held_on = body.held_on
    c.special_type = body.special_type if body.kind == COUNSEL_SPECIAL else None
    c.title_enc = encrypt(body.title) if (body.kind == COUNSEL_SPECIAL and body.title) else None
    c.counselors = body.counselors
    c.content_enc = encrypt(body.content)
    c.opinion_enc = encrypt(body.opinion) if (body.kind == COUNSEL_YEAR_END and body.opinion) else None
    c.follow_up_enc = encrypt(body.follow_up) if body.follow_up else None


def _snapshot(c: Counsel) -> tuple:
    return (
        c.held_on, c.year, c.special_type, _dec(c.title_enc), c.counselors,
        decrypt(c.content_enc), _dec(c.opinion_enc), _dec(c.follow_up_enc),
    )


@router.post("/cards/{card_id}/counsels", response_model=CounselDetail, status_code=201)
def add_counsel(card_id: int, body: CounselIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = card_router.get_card(db, card_id)
    year = _validate(db, card, body)
    c = Counsel(card_id=card.id, created_by_id=actor.id)
    _apply(c, body, year)
    db.add(c)
    db.commit()
    db.refresh(c)
    return detail_out(db, c, card)


@router.put("/counsels/{cid}", response_model=CounselDetail)
def edit_counsel(cid: int, body: CounselIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    c = _get(db, cid)
    if c.deleted_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "휴지통의 기록은 복구한 뒤 수정하세요.")
    if body.kind != c.kind:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "상담 종류는 바꿀 수 없습니다.")
    card = card_router.get_card(db, c.card_id)
    year = _validate(db, card, body, exclude_id=c.id)
    before = _snapshot(c)
    rev = CounselRevision(
        counsel_id=c.id, held_on=c.held_on, year=c.year, special_type=c.special_type, title_enc=c.title_enc,
        counselors=c.counselors, content_enc=c.content_enc, opinion_enc=c.opinion_enc, follow_up_enc=c.follow_up_enc,
        edited_by_id=actor.id,
    )
    _apply(c, body, year)
    if _snapshot(c) != before:
        db.add(rev)
        c.updated_by_id, c.updated_at = actor.id, timeutil.utcnow()
        db.commit()
    else:
        db.rollback()
    db.expire_all()
    return detail_out(db, _get(db, cid), card)


@router.delete("/counsels/{cid}", response_model=CounselSummary)
def delete_counsel(cid: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    c = _get(db, cid)
    if c.deleted_at is None:
        c.deleted_at, c.deleted_by_id = timeutil.utcnow(), actor.id
        db.commit()
    return _summary(c, {}, 0)


@router.post("/counsels/{cid}/restore", response_model=CounselSummary)
def restore_counsel(cid: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    c = _get(db, cid)
    if c.deleted_at is not None and c.kind == COUNSEL_YEAR_END:
        dup = db.scalar(
            select(Counsel.id).where(
                Counsel.card_id == c.card_id, Counsel.kind == COUNSEL_YEAR_END, Counsel.year == c.year,
                Counsel.deleted_at.is_(None), Counsel.id != c.id,
            )
        )
        if dup is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, f"{c.year}년 연말 상담이 이미 있어 복구할 수 없습니다.")
    c.deleted_at, c.deleted_by_id = None, None
    db.commit()
    return _summary(c, {}, 0)


@router.post("/counsels/{cid}/files", response_model=CounselDetail, status_code=201)
async def upload_counsel_file(
    cid: int, file: UploadFile = File(...), db: Session = Depends(get_db), actor: User = Depends(require_admin)
):
    c = _get(db, cid)
    if c.deleted_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "휴지통의 기록에는 파일을 올릴 수 없습니다.")
    card = card_router.get_card(db, c.card_id)
    stored = await filestore.save_upload(file)
    db.add(
        CardFile(
            card_id=card.id, category=FILE_COUNSEL, counsel_id=c.id, original_name=stored.original_name,
            stored_name=stored.stored_name, content_type=stored.content_type, size=stored.size, uploaded_by_id=actor.id,
        )
    )
    db.commit()
    return detail_out(db, c, card)


class TrashCounselItem(BaseModel):
    id: int
    card_id: int
    card_name: str
    kind: str
    held_on: date
    label: str
    deleted_at: datetime
    deleted_by: str | None


@router.get("/trash/counsels", response_model=list[TrashCounselItem])
def trash_counsels(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """설정 > 휴지통: 삭제된 상담 기록. 내용은 보이지 않고 종류·날짜만 표시한다."""
    rows = db.execute(
        select(Counsel, Card.name).join(Card, Card.id == Counsel.card_id).where(Counsel.deleted_at.is_not(None)).order_by(Counsel.deleted_at.desc())
    ).all()
    names = card_router.user_names(db, {c.deleted_by_id for c, _ in rows})
    return [
        TrashCounselItem(
            id=c.id, card_id=c.card_id, card_name=n, kind=c.kind, held_on=c.held_on,
            label=f"{c.year} 연말 상담" if c.kind == COUNSEL_YEAR_END else f"특별 상담 · {SPECIAL_TYPES.get(c.special_type or '', '')}",
            deleted_at=c.deleted_at, deleted_by=names.get(c.deleted_by_id),
        )
        for c, n in rows
    ]


def _has_counsel(db: Session, card: Card) -> str | None:
    n = db.scalar(select(func.count()).select_from(Counsel).where(Counsel.card_id == card.id))
    return "상담" if n else None


register_record_check(_has_counsel)
