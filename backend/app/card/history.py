"""통합 히스토리와 연도별 요약표(spec 7장).

히스토리는 저장된 기록에서 바로 만든다(별도 복사본 없음):
- 이벤트(상태 변경·부서 이동·평가 확정·파일 삭제 등 시스템 기록, 일반 이벤트)
- 연봉 변경·보너스(휴지통에 있는 것 제외)
- 연말·특별 상담(휴지통 제외, 내용은 상세 조회로만)
"""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.models import User
from app.auth.sessions import require_admin
from app.card import compensation as comp
from app.card import counsels as cs
from app.card import evaluations as ev_mod
from app.card import router as card_router
from app.card.models import (
    BONUS_TYPES,
    COUNSEL_YEAR_END,
    EVAL_CONFIRMED,
    EVENT_USER,
    SALARY_TYPES,
    SPECIAL_TYPES,
    CardEvaluation,
    CardEvent,
)
from app.card.schemas import EventOut
from app.db import get_db

router = APIRouter(prefix="/api", tags=["history"])

Category = Literal["evaluation", "compensation", "counsel", "move", "other"]
CATEGORY_LABEL = {"evaluation": "평가", "compensation": "보상", "counsel": "상담", "move": "인사 이동", "other": "기타"}


class HistoryItem(BaseModel):
    key: str  # 화면 key(종류+id)
    source: Literal["event", "salary", "bonus", "counsel"]
    source_id: int
    category: Category
    date: date
    title: str  # 한 줄 요약
    detail: str | None  # 펼쳤을 때 보여 줄 내용(상담은 상세 조회로 연다)
    system: bool  # 시스템 기록(수정·삭제 불가)
    event: EventOut | None = None  # 일반 이벤트면 수정·삭제·이력용 원본


def _event_category(ev: CardEvent) -> Category:
    if ev.kind == EVENT_USER:
        return "other"
    cat = (ev.data or {}).get("category")
    return cat if cat in CATEGORY_LABEL else "other"


def _grade_text(grades: dict[int, str], year: int | None) -> str:
    if not year:
        return ""
    g = grades.get(year)
    return f" · {year} 평가 {g}" if g else f" · {year} 평가"


def history_items(db: Session, card_id: int, amounts: bool = True) -> list[HistoryItem]:
    """amounts=False면 연봉·보너스 항목에서 금액·인상률을 빼고 종류만 보여 준다(연봉 표시 전)."""
    items: list[HistoryItem] = []
    events = list(db.scalars(select(CardEvent).where(CardEvent.card_id == card_id, CardEvent.deleted_at.is_(None))))
    for e, out in zip(events, card_router.events_out(db, events)):
        items.append(
            HistoryItem(
                key=f"event-{e.id}", source="event", source_id=e.id, category=_event_category(e), date=e.occurred_on,
                title=e.title, detail=e.content, system=e.kind != EVENT_USER, event=out,
            )
        )
    grades = comp.confirmed_grades(db, card_id)
    for r in comp.active_salaries(db, card_id):
        before, after = comp._won(r.before_enc), comp._won(r.after_enc)
        rate = comp.raise_rate(before, after)
        amount = f"{before:,} → {after:,}원 ({rate:+.2f}%)" if before else f"{after:,}원"
        label = f"{r.effective_on.year} {SALARY_TYPES[r.change_type]}" + (f" {amount}" if amounts else "")
        items.append(
            HistoryItem(
                key=f"salary-{r.id}", source="salary", source_id=r.id, category="compensation", date=r.effective_on,
                title=f"{label}{_grade_text(grades, r.eval_year)}",
                detail=comp._dec(r.memo_enc) if amounts else None, system=False,
            )
        )
    for b in comp.active_bonuses(db, card_id):
        items.append(
            HistoryItem(
                key=f"bonus-{b.id}", source="bonus", source_id=b.id, category="compensation", date=b.paid_on,
                title=f"보너스({BONUS_TYPES[b.kind]})" + (f" {comp._won(b.amount_enc):,}원" if amounts else "") + _grade_text(grades, b.eval_year),
                detail=comp._dec(b.memo_enc) if amounts else None, system=False,
            )
        )
    for c in cs.counsels_of(db, card_id):
        if c.deleted_at is not None:
            continue
        if c.kind == COUNSEL_YEAR_END:
            title = f"{c.year} 연말 상담 (상담자: {c.counselors})"
        else:
            title = f"특별 상담[{SPECIAL_TYPES.get(c.special_type or '', '')}] {cs._dec(c.title_enc) or ''} (상담자: {c.counselors})"
        items.append(
            HistoryItem(
                key=f"counsel-{c.id}", source="counsel", source_id=c.id, category="counsel", date=c.held_on,
                title=title, detail=None, system=False,
            )
        )
    order = {"event": 0, "counsel": 1, "salary": 2, "bonus": 3}
    items.sort(key=lambda i: (i.date, -order[i.source], i.source_id), reverse=True)
    return items


class HistoryOut(BaseModel):
    items: list[HistoryItem]
    years: list[int]  # 연도 필터 선택지(기록이 있는 연도, 최신순)
    categories: dict[str, str]


@router.get("/cards/{card_id}/history", response_model=HistoryOut)
def get_history(
    card_id: int,
    category: Category | None = None,
    year: int | None = Query(None, ge=1900, le=3000),
    amounts: bool = False,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
):
    """amounts=true(화면의 "연봉·보너스 보기")일 때만 금액을 넣는다. 금액 열람은 감사 로그 대상(E단계)."""
    card = card_router.get_card(db, card_id)
    if amounts:
        for hook in comp.on_salary_view:
            hook(db, actor, card.id, "history_amounts")
    items = history_items(db, card_id, amounts)
    years = sorted({i.date.year for i in items}, reverse=True)
    if category:
        items = [i for i in items if i.category == category]
    if year:
        items = [i for i in items if i.date.year == year]
    return HistoryOut(items=items, years=years, categories=CATEGORY_LABEL)


# ======================= 연도별 요약표 =======================


class YearSummary(BaseModel):
    year: int
    grade: str | None
    year_end_salary: int | None
    raise_rate: float | None  # 직전 연말 대비 연말 기준 연봉 변화율
    guideline_rate: float | None  # 그 해 연봉 변경에 연결한 평가의 권장 인상률
    diff_pp: float | None
    bonus_total: int | None
    year_end_counsel: date | None  # 연말 상담일
    special_counsel_count: int


@router.get("/cards/{card_id}/yearly-summary", response_model=list[YearSummary])
def yearly_summary(
    card_id: int, amounts: bool = False, db: Session = Depends(get_db), actor: User = Depends(require_admin)
):
    """입사 연도부터 올해까지 한 줄씩. 기록이 없는 칸은 비워 둔다.
    amounts=false면 연봉·보너스 금액 칸을 비운다(인상률·등급·상담은 그대로)."""
    card = card_router.get_card(db, card_id)
    if amounts:
        for hook in comp.on_salary_view:
            hook(db, actor, card.id, "yearly_summary_amounts")
    years = ev_mod.evaluation_years(card)
    grades = dict(
        db.execute(
            select(CardEvaluation.year, CardEvaluation.grade).where(
                CardEvaluation.card_id == card.id, CardEvaluation.status == EVAL_CONFIRMED
            )
        ).all()
    )
    sal = comp.active_salaries(db, card.id)
    bon = comp.active_bonuses(db, card.id)
    tables = comp.guideline_tables(db)
    counsels = [c for c in cs.counsels_of(db, card.id) if c.deleted_at is None]
    out = []
    for y in years:
        end = comp.salary_as_of(sal, date(y, 12, 31))
        prev = comp.salary_as_of(sal, date(y - 1, 12, 31))
        rate = comp.raise_rate(prev, end) if prev and end and prev != end else (0.0 if prev and end else None)
        linked = [r for r in sal if r.effective_on.year == y and r.eval_year]
        g_rate = None
        if linked:
            last = linked[-1]
            g_rate, _ = comp.guideline_for(tables, last.effective_on.year, grades.get(last.eval_year))
        bonus_amounts = [comp._won(b.amount_enc) for b in bon if b.paid_on.year == y]
        ye = next((c for c in counsels if c.kind == COUNSEL_YEAR_END and c.year == y), None)
        out.append(
            YearSummary(
                year=y,
                grade=grades.get(y),
                year_end_salary=end if amounts else None,
                raise_rate=rate,
                guideline_rate=g_rate,
                diff_pp=round(rate - g_rate, 2) if (rate is not None and g_rate is not None) else None,
                bonus_total=(sum(bonus_amounts) if bonus_amounts else None) if amounts else None,
                year_end_counsel=ye.held_on if ye else None,
                special_counsel_count=sum(1 for c in counsels if c.kind != COUNSEL_YEAR_END and c.held_on.year == y),
            )
        )
    return out
