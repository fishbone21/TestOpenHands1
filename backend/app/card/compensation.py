"""연봉·보너스 API(spec 5장)와 등급별 권장 인상률(설정).

- 금액은 원 단위 정수, 암호화해 저장한다(spec 8장). 계산은 복호화한 뒤 서버에서 한다.
- 인상률 = (변경 후 − 변경 전) ÷ 변경 전 × 100, 소수 둘째 자리 반올림. 따로 입력받지 않는다.
- 현재 연봉: 적용일이 오늘 이전인 기록 중 가장 최근. 미래 적용일은 "예정".
- 권장 인상률 표는 평가 연도별. 그 연도 표가 없으면 그 이전 가장 최근 연도의 표(없으면 가장 최근 표)를 쓴다.
  참고 표시만 하며 금액을 자동으로 채우지 않는다.
- 수정은 이전 값을 이력으로, 삭제는 휴지통으로(복구 가능).
"""
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.models import User
from app.auth.sessions import require_admin
from app.card import evaluations as ev_mod
from app.card import router as card_router
from app.card.models import (
    BONUS_TYPES,
    EVAL_CONFIRMED,
    GRADES,
    SALARY_TYPES,
    Bonus,
    BonusRevision,
    Card,
    CardEvaluation,
    RaiseGuideline,
    RaiseGuidelineRevision,
    SalaryChange,
    SalaryChangeRevision,
)
from app.card.schemas import LongText
from app.card.service import register_record_check
from app.common import timeutil
from app.common.crypto import decrypt, encrypt
from app.db import get_db

router = APIRouter(prefix="/api", tags=["compensation"])

Won = Annotated[int, Field(ge=0, le=100_000_000_000)]  # 원 단위 정수(최대 1,000억)


def _won(v: str | None) -> int | None:
    return int(decrypt(v)) if v else None


def _enc_won(v: int | None) -> str | None:
    return encrypt(str(int(v))) if v is not None else None


def _dec(v: str | None) -> str | None:
    return decrypt(v) if v else None


def raise_rate(before: int | None, after: int | None) -> float | None:
    if not before or after is None:
        return None
    r = (Decimal(after) - Decimal(before)) / Decimal(before) * 100
    return float(r.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# ======================= 계산 =======================


def active_salaries(db: Session, card_id: int) -> list[SalaryChange]:
    return list(
        db.scalars(
            select(SalaryChange)
            .where(SalaryChange.card_id == card_id, SalaryChange.deleted_at.is_(None))
            .order_by(SalaryChange.effective_on, SalaryChange.id)
        )
    )


def active_bonuses(db: Session, card_id: int) -> list[Bonus]:
    return list(
        db.scalars(
            select(Bonus).where(Bonus.card_id == card_id, Bonus.deleted_at.is_(None)).order_by(Bonus.paid_on, Bonus.id)
        )
    )


def salary_as_of(rows: list[SalaryChange], day: date) -> int | None:
    """그날 기준 연봉: 적용일이 그날 이전인 기록 중 가장 최근."""
    cur = None
    for r in rows:
        if r.effective_on <= day:
            cur = r
    return _won(cur.after_enc) if cur else None


def confirmed_grades(db: Session, card_id: int) -> dict[int, str]:
    return dict(
        db.execute(
            select(CardEvaluation.year, CardEvaluation.grade).where(
                CardEvaluation.card_id == card_id, CardEvaluation.status == EVAL_CONFIRMED
            )
        ).all()
    )


def guideline_tables(db: Session) -> dict[int, dict[str, float]]:
    out: dict[int, dict[str, float]] = {}
    for g in db.scalars(select(RaiseGuideline)):
        out.setdefault(g.year, {})[g.grade] = float(g.rate)
    return out


def guideline_for(tables: dict[int, dict[str, float]], year: int, grade: str | None) -> tuple[float | None, int | None]:
    """(권장 인상률, 적용한 표의 연도). year는 인상이 적용되는 연도(연봉 변경 적용일의 연도).
    그 연도 표가 없으면 이전 가장 최근 연도, 그것도 없으면 가장 최근 표. 등급은 연결한 평가의 확정 등급."""
    if not grade or not tables:
        return None, None
    earlier = [y for y in tables if y <= year]
    table_year = max(earlier) if earlier else max(tables)
    return tables[table_year].get(grade), table_year


# ======================= 입출력 =======================


class SalaryIn(BaseModel):
    effective_on: date
    change_type: Literal[tuple(SALARY_TYPES)]  # type: ignore[valid-type]
    before: Won | None = None
    after: Won
    eval_year: int | None = Field(None, ge=1900, le=3000)
    memo: LongText = None


class BonusIn(BaseModel):
    paid_on: date
    kind: Literal[tuple(BONUS_TYPES)]  # type: ignore[valid-type]
    amount: Won
    eval_year: int | None = Field(None, ge=1900, le=3000)
    memo: LongText = None


class SalaryRevisionOut(BaseModel):
    effective_on: date
    change_type: str
    before: int | None
    after: int
    eval_year: int | None
    memo: str | None
    edited_by: str | None
    edited_at: datetime


class SalaryOut(BaseModel):
    id: int
    effective_on: date
    change_type: str
    before: int | None
    after: int
    raise_rate: float | None
    eval_year: int | None
    eval_grade: str | None
    guideline_rate: float | None  # 연결한 평가 등급의 권장 인상률
    guideline_year: int | None
    guideline_amount: int | None  # 변경 전 연봉에 권장 인상률을 적용한 참고 금액
    diff_pp: float | None  # 실제 인상률 − 권장 인상률(%p)
    scheduled: bool  # 적용일이 미래("예정")
    memo: str | None
    created_by: str | None
    created_at: datetime
    updated_by: str | None
    updated_at: datetime | None
    deleted_at: datetime | None
    revisions: list[SalaryRevisionOut]


class BonusRevisionOut(BaseModel):
    paid_on: date
    kind: str
    amount: int
    eval_year: int | None
    memo: str | None
    edited_by: str | None
    edited_at: datetime


class BonusOut(BaseModel):
    id: int
    paid_on: date
    kind: str
    amount: int
    eval_year: int | None
    eval_grade: str | None
    memo: str | None
    created_by: str | None
    created_at: datetime
    updated_by: str | None
    updated_at: datetime | None
    deleted_at: datetime | None
    revisions: list[BonusRevisionOut]


class BonusYearOut(BaseModel):
    year: int
    total: int
    year_end_salary: int | None
    ratio: float | None  # 보너스 합계 ÷ 연말 기준 연봉 × 100


class CompensationOut(BaseModel):
    current_salary: int | None
    current_since: date | None
    scheduled: SalaryOut | None  # 가장 가까운 예정 기록
    salary_changes: list[SalaryOut]  # 최신순
    bonuses: list[BonusOut]  # 최신순
    bonus_by_year: list[BonusYearOut]  # 최신순
    deleted_salary_changes: list[SalaryOut]
    deleted_bonuses: list[BonusOut]


def _names_for(db: Session, rows) -> dict[int, str]:
    ids: set[int | None] = set()
    for r in rows:
        ids |= {r.created_by_id, r.updated_by_id, r.deleted_by_id, *(x.edited_by_id for x in r.revisions)}
    return card_router.user_names(db, ids)


def salary_out(r: SalaryChange, grades: dict[int, str], tables, names: dict[int, str]) -> SalaryOut:
    before, after = _won(r.before_enc), _won(r.after_enc)
    rate = raise_rate(before, after)
    grade = grades.get(r.eval_year) if r.eval_year else None
    g_rate, g_year = guideline_for(tables, r.effective_on.year, grade) if r.eval_year else (None, None)
    g_amount = None
    if g_rate is not None and before:
        g_amount = int((Decimal(before) * (1 + Decimal(str(g_rate)) / 100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    diff = round(rate - g_rate, 2) if (rate is not None and g_rate is not None) else None
    return SalaryOut(
        id=r.id,
        effective_on=r.effective_on,
        change_type=r.change_type,
        before=before,
        after=after,
        raise_rate=rate,
        eval_year=r.eval_year,
        eval_grade=grade,
        guideline_rate=g_rate,
        guideline_year=g_year,
        guideline_amount=g_amount,
        diff_pp=diff,
        scheduled=r.effective_on > timeutil.today(),
        memo=_dec(r.memo_enc),
        created_by=names.get(r.created_by_id),
        created_at=r.created_at,
        updated_by=names.get(r.updated_by_id),
        updated_at=r.updated_at,
        deleted_at=r.deleted_at,
        revisions=[
            SalaryRevisionOut(
                effective_on=x.effective_on,
                change_type=x.change_type,
                before=_won(x.before_enc),
                after=_won(x.after_enc),
                eval_year=x.eval_year,
                memo=_dec(x.memo_enc),
                edited_by=names.get(x.edited_by_id),
                edited_at=x.edited_at,
            )
            for x in r.revisions
        ],
    )


def bonus_out(b: Bonus, grades: dict[int, str], names: dict[int, str]) -> BonusOut:
    return BonusOut(
        id=b.id,
        paid_on=b.paid_on,
        kind=b.kind,
        amount=_won(b.amount_enc),
        eval_year=b.eval_year,
        eval_grade=grades.get(b.eval_year) if b.eval_year else None,
        memo=_dec(b.memo_enc),
        created_by=names.get(b.created_by_id),
        created_at=b.created_at,
        updated_by=names.get(b.updated_by_id),
        updated_at=b.updated_at,
        deleted_at=b.deleted_at,
        revisions=[
            BonusRevisionOut(
                paid_on=x.paid_on,
                kind=x.kind,
                amount=_won(x.amount_enc),
                eval_year=x.eval_year,
                memo=_dec(x.memo_enc),
                edited_by=names.get(x.edited_by_id),
                edited_at=x.edited_at,
            )
            for x in b.revisions
        ],
    )


def bonus_by_year(salaries: list[SalaryChange], bonuses: list[Bonus]) -> list[BonusYearOut]:
    totals: dict[int, int] = {}
    for b in bonuses:
        totals[b.paid_on.year] = totals.get(b.paid_on.year, 0) + _won(b.amount_enc)
    out = []
    for year in sorted(totals, reverse=True):
        sal = salary_as_of(salaries, date(year, 12, 31))
        ratio = round(totals[year] / sal * 100, 2) if sal else None
        out.append(BonusYearOut(year=year, total=totals[year], year_end_salary=sal, ratio=ratio))
    return out


def compensation_out(db: Session, card: Card) -> CompensationOut:
    all_sal = list(db.scalars(select(SalaryChange).where(SalaryChange.card_id == card.id)))
    all_bon = list(db.scalars(select(Bonus).where(Bonus.card_id == card.id)))
    names = _names_for(db, [*all_sal, *all_bon])
    grades = confirmed_grades(db, card.id)
    tables = guideline_tables(db)
    sal = sorted([r for r in all_sal if r.deleted_at is None], key=lambda r: (r.effective_on, r.id))
    bon = sorted([b for b in all_bon if b.deleted_at is None], key=lambda b: (b.paid_on, b.id))
    today = timeutil.today()
    past = [r for r in sal if r.effective_on <= today]
    future = [r for r in sal if r.effective_on > today]
    return CompensationOut(
        current_salary=_won(past[-1].after_enc) if past else None,
        current_since=past[-1].effective_on if past else None,
        scheduled=salary_out(future[0], grades, tables, names) if future else None,
        salary_changes=[salary_out(r, grades, tables, names) for r in reversed(sal)],
        bonuses=[bonus_out(b, grades, names) for b in reversed(bon)],
        bonus_by_year=bonus_by_year(sal, bon),
        deleted_salary_changes=[
            salary_out(r, grades, tables, names) for r in sorted(all_sal, key=lambda r: r.id) if r.deleted_at is not None
        ],
        deleted_bonuses=[bonus_out(b, grades, names) for b in sorted(all_bon, key=lambda b: b.id) if b.deleted_at is not None],
    )


# 연봉 열람 감사 기록 등 확장점(E단계): fn(db, actor, card_id | None, action)
on_salary_view: list = []


@router.get("/cards/{card_id}/compensation", response_model=CompensationOut)
def get_compensation(card_id: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = card_router.get_card(db, card_id)
    for hook in on_salary_view:
        hook(db, actor, card.id, "compensation_view")
    return compensation_out(db, card)


# ======================= 연봉 변경 =======================


def _check_salary(body: SalaryIn) -> None:
    if body.change_type != "initial" and body.before is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "최초 연봉이 아니면 변경 전 연봉을 입력해야 합니다.")
    if body.change_type != "initial" and body.before == 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "변경 전 연봉은 0원보다 커야 합니다.")


def _check_eval_year(card: Card, year: int | None) -> None:
    if year is not None and year not in ev_mod.evaluation_years(card):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "연결할 평가 연도가 재직 기간 밖입니다.")


def _get_salary(db: Session, sid: int) -> SalaryChange:
    r = db.get(SalaryChange, sid)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "연봉 기록을 찾을 수 없습니다.")
    return r


@router.post("/cards/{card_id}/salary-changes", response_model=CompensationOut, status_code=201)
def add_salary(card_id: int, body: SalaryIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = card_router.get_card(db, card_id)
    _check_salary(body)
    _check_eval_year(card, body.eval_year)
    db.add(
        SalaryChange(
            card_id=card.id,
            effective_on=body.effective_on,
            change_type=body.change_type,
            before_enc=_enc_won(body.before) if body.change_type != "initial" else None,
            after_enc=_enc_won(body.after),
            eval_year=body.eval_year,
            memo_enc=encrypt(body.memo) if body.memo else None,
            created_by_id=actor.id,
        )
    )
    db.commit()
    return compensation_out(db, card)


@router.put("/salary-changes/{sid}", response_model=CompensationOut)
def edit_salary(sid: int, body: SalaryIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    r = _get_salary(db, sid)
    if r.deleted_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "휴지통의 기록은 복구한 뒤 수정하세요.")
    card = card_router.get_card(db, r.card_id)
    _check_salary(body)
    _check_eval_year(card, body.eval_year)
    before = body.before if body.change_type != "initial" else None
    new = (body.effective_on, body.change_type, before, body.after, body.eval_year, body.memo)
    old = (r.effective_on, r.change_type, _won(r.before_enc), _won(r.after_enc), r.eval_year, _dec(r.memo_enc))
    if new != old:
        db.add(
            SalaryChangeRevision(
                salary_change_id=r.id,
                effective_on=r.effective_on,
                change_type=r.change_type,
                before_enc=r.before_enc,
                after_enc=r.after_enc,
                eval_year=r.eval_year,
                memo_enc=r.memo_enc,
                edited_by_id=actor.id,
            )
        )
        r.effective_on, r.change_type, r.eval_year = body.effective_on, body.change_type, body.eval_year
        r.before_enc, r.after_enc = _enc_won(before), _enc_won(body.after)
        r.memo_enc = encrypt(body.memo) if body.memo else None
        r.updated_by_id, r.updated_at = actor.id, timeutil.utcnow()
        db.commit()
    db.expire_all()
    return compensation_out(db, card)


@router.delete("/salary-changes/{sid}", response_model=CompensationOut)
def delete_salary(sid: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    r = _get_salary(db, sid)
    if r.deleted_at is None:
        r.deleted_at, r.deleted_by_id = timeutil.utcnow(), actor.id
        db.commit()
    return compensation_out(db, card_router.get_card(db, r.card_id))


@router.post("/salary-changes/{sid}/restore", response_model=CompensationOut)
def restore_salary(sid: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    r = _get_salary(db, sid)
    r.deleted_at, r.deleted_by_id = None, None
    db.commit()
    return compensation_out(db, card_router.get_card(db, r.card_id))


# ======================= 보너스 =======================


def _get_bonus(db: Session, bid: int) -> Bonus:
    b = db.get(Bonus, bid)
    if b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "보너스 기록을 찾을 수 없습니다.")
    return b


@router.post("/cards/{card_id}/bonuses", response_model=CompensationOut, status_code=201)
def add_bonus(card_id: int, body: BonusIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = card_router.get_card(db, card_id)
    _check_eval_year(card, body.eval_year)
    db.add(
        Bonus(
            card_id=card.id,
            paid_on=body.paid_on,
            kind=body.kind,
            amount_enc=_enc_won(body.amount),
            eval_year=body.eval_year,
            memo_enc=encrypt(body.memo) if body.memo else None,
            created_by_id=actor.id,
        )
    )
    db.commit()
    return compensation_out(db, card)


@router.put("/bonuses/{bid}", response_model=CompensationOut)
def edit_bonus(bid: int, body: BonusIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    b = _get_bonus(db, bid)
    if b.deleted_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "휴지통의 기록은 복구한 뒤 수정하세요.")
    card = card_router.get_card(db, b.card_id)
    _check_eval_year(card, body.eval_year)
    new = (body.paid_on, body.kind, body.amount, body.eval_year, body.memo)
    old = (b.paid_on, b.kind, _won(b.amount_enc), b.eval_year, _dec(b.memo_enc))
    if new != old:
        db.add(
            BonusRevision(
                bonus_id=b.id,
                paid_on=b.paid_on,
                kind=b.kind,
                amount_enc=b.amount_enc,
                eval_year=b.eval_year,
                memo_enc=b.memo_enc,
                edited_by_id=actor.id,
            )
        )
        b.paid_on, b.kind, b.eval_year = body.paid_on, body.kind, body.eval_year
        b.amount_enc = _enc_won(body.amount)
        b.memo_enc = encrypt(body.memo) if body.memo else None
        b.updated_by_id, b.updated_at = actor.id, timeutil.utcnow()
        db.commit()
    db.expire_all()
    return compensation_out(db, card)


@router.delete("/bonuses/{bid}", response_model=CompensationOut)
def delete_bonus(bid: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    b = _get_bonus(db, bid)
    if b.deleted_at is None:
        b.deleted_at, b.deleted_by_id = timeutil.utcnow(), actor.id
        db.commit()
    return compensation_out(db, card_router.get_card(db, b.card_id))


@router.post("/bonuses/{bid}/restore", response_model=CompensationOut)
def restore_bonus(bid: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    b = _get_bonus(db, bid)
    b.deleted_at, b.deleted_by_id = None, None
    db.commit()
    return compensation_out(db, card_router.get_card(db, b.card_id))


# ======================= 권장 인상률(설정) =======================


Rate = Annotated[float, Field(ge=-100, le=1000)]


class GuidelineIn(BaseModel):
    rates: dict[Literal[GRADES], Rate | None]  # type: ignore[valid-type]


class GuidelineYearOut(BaseModel):
    year: int
    rates: dict[str, float | None]


class GuidelineRevisionOut(BaseModel):
    year: int
    grade: str
    old_rate: float | None
    new_rate: float | None
    edited_by: str | None
    edited_at: datetime


class GuidelinesOut(BaseModel):
    years: list[GuidelineYearOut]  # 최신순
    revisions: list[GuidelineRevisionOut]  # 최신순


def _guidelines_out(db: Session) -> GuidelinesOut:
    tables = guideline_tables(db)
    revs = list(db.scalars(select(RaiseGuidelineRevision).order_by(RaiseGuidelineRevision.id.desc()).limit(200)))
    names = card_router.user_names(db, {r.edited_by_id for r in revs})
    return GuidelinesOut(
        years=[GuidelineYearOut(year=y, rates={g: tables[y].get(g) for g in GRADES}) for y in sorted(tables, reverse=True)],
        revisions=[
            GuidelineRevisionOut(
                year=r.year,
                grade=r.grade,
                old_rate=float(r.old_rate) if r.old_rate is not None else None,
                new_rate=float(r.new_rate) if r.new_rate is not None else None,
                edited_by=names.get(r.edited_by_id),
                edited_at=r.edited_at,
            )
            for r in revs
        ],
    )


@router.get("/raise-guidelines", response_model=GuidelinesOut)
def list_guidelines(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _guidelines_out(db)


@router.put("/raise-guidelines/{year}", response_model=GuidelinesOut)
def save_guideline(year: int, body: GuidelineIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    if not 1900 <= year <= 3000:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "연도가 올바르지 않습니다.")
    existing = {g.grade: g for g in db.scalars(select(RaiseGuideline).where(RaiseGuideline.year == year))}
    for grade, rate in body.rates.items():
        cur = existing.get(grade)
        new = Decimal(str(rate)).quantize(Decimal("0.01")) if rate is not None else None
        old = cur.rate if cur else None
        if old == new:
            continue
        db.add(RaiseGuidelineRevision(year=year, grade=grade, old_rate=old, new_rate=new, edited_by_id=actor.id))
        if new is None:
            db.delete(cur)
        elif cur is None:
            db.add(RaiseGuideline(year=year, grade=grade, rate=new, updated_by_id=actor.id))
        else:
            cur.rate, cur.updated_by_id, cur.updated_at = new, actor.id, timeutil.utcnow()
    db.commit()
    return _guidelines_out(db)


class GuideLookupOut(BaseModel):
    eval_year: int
    apply_year: int
    grade: str | None
    rate: float | None
    table_year: int | None


@router.get("/cards/{card_id}/raise-guide", response_model=GuideLookupOut)
def raise_guide(
    card_id: int,
    eval_year: int,
    apply_year: int | None = Query(None, ge=1900, le=3000),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """연봉 입력 화면의 참고 표시: 연결한 평가의 확정 등급과, 인상 적용 연도 표의 권장 인상률."""
    card = card_router.get_card(db, card_id)
    grade = confirmed_grades(db, card.id).get(eval_year)
    year = apply_year or eval_year + 1
    rate, table_year = guideline_for(guideline_tables(db), year, grade)
    return GuideLookupOut(eval_year=eval_year, apply_year=year, grade=grade, rate=rate, table_year=table_year)


# ======================= 휴지통(설정) =======================


class TrashCompItem(BaseModel):
    kind: Literal["salary", "bonus"]
    id: int
    card_id: int
    card_name: str
    date: date
    label: str
    deleted_at: datetime
    deleted_by: str | None


@router.get("/trash/compensation", response_model=list[TrashCompItem])
def trash_compensation(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """설정 > 휴지통: 삭제된 연봉·보너스 기록. 금액은 목록에 보이지 않게 구분만 표시한다."""
    sal = db.execute(
        select(SalaryChange, Card.name).join(Card, Card.id == SalaryChange.card_id).where(SalaryChange.deleted_at.is_not(None))
    ).all()
    bon = db.execute(select(Bonus, Card.name).join(Card, Card.id == Bonus.card_id).where(Bonus.deleted_at.is_not(None))).all()
    names = card_router.user_names(db, {r.deleted_by_id for r, _ in sal} | {b.deleted_by_id for b, _ in bon})
    items = [
        TrashCompItem(
            kind="salary", id=r.id, card_id=r.card_id, card_name=n, date=r.effective_on,
            label=f"연봉 기록 · {SALARY_TYPES[r.change_type]}", deleted_at=r.deleted_at, deleted_by=names.get(r.deleted_by_id),
        )
        for r, n in sal
    ] + [
        TrashCompItem(
            kind="bonus", id=b.id, card_id=b.card_id, card_name=n, date=b.paid_on,
            label=f"보너스 · {BONUS_TYPES[b.kind]}", deleted_at=b.deleted_at, deleted_by=names.get(b.deleted_by_id),
        )
        for b, n in bon
    ]
    return sorted(items, key=lambda x: x.deleted_at, reverse=True)


# ======================= 다른 모듈과의 연결 =======================


def _has_compensation(db: Session, card: Card) -> str | None:
    n = db.scalar(select(func.count()).select_from(SalaryChange).where(SalaryChange.card_id == card.id))
    m = db.scalar(select(func.count()).select_from(Bonus).where(Bonus.card_id == card.id))
    return "연봉·보너스" if (n or m) else None


register_record_check(_has_compensation)


def _eval_compensation(db: Session, card: Card, year: int) -> dict:
    """평가 화면에 보여 줄 그 해(연결 평가 기준) 연봉 인상률·보너스."""
    sal = [r for r in active_salaries(db, card.id) if r.eval_year == year]
    bon = [b for b in active_bonuses(db, card.id) if b.eval_year == year]
    last = sal[-1] if sal else None
    return {
        "raise_rate": raise_rate(_won(last.before_enc), _won(last.after_enc)) if last else None,
        "bonus_total": sum(_won(b.amount_enc) for b in bon) if bon else None,
        "salary_change_count": len(sal),
    }


ev_mod.compensation_summary.append(_eval_compensation)


def current_salaries(db: Session, card_ids: list[int]) -> dict[int, int | None]:
    today = timeutil.today()
    rows = db.scalars(
        select(SalaryChange)
        .where(SalaryChange.card_id.in_(card_ids or [0]), SalaryChange.deleted_at.is_(None), SalaryChange.effective_on <= today)
        .order_by(SalaryChange.card_id, SalaryChange.effective_on, SalaryChange.id)
    )
    out: dict[int, int | None] = {cid: None for cid in card_ids}
    for r in rows:
        out[r.card_id] = _won(r.after_enc)
    return out


def _salary_fill(db: Session, actor: User, items) -> None:
    sal = current_salaries(db, [i.id for i in items])
    for i in items:
        i.salary = sal.get(i.id)
    for hook in on_salary_view:
        hook(db, actor, None, "list_salary_shown")


card_router.list_extras["salary_fill"] = _salary_fill
card_router.list_extras["salary_map"] = current_salaries
