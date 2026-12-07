"""card 앱 도메인 로직: 공백 기간 계산, 정규화, 시스템 이벤트 기록."""
import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.admin.models import User
from app.card.models import (
    EVENT_SYSTEM,
    STATUS_LABEL,
    Card,
    CardActivity,
    CardCareer,
    CardEducation,
    CardEvent,
)
from app.common import timeutil

GAP_MIN_MONTHS = 3  # spec 3장: 3개월 이상인 공백만 표시(기본값)
PARTTIME_MIN_MONTHS = 3  # 3개월 이상 아르바이트만 소속 기간으로 본다


def normalize_email(v: str) -> str:
    return v.strip().lower()


def normalize_phone(v: str) -> str:
    return re.sub(r"\D", "", v)


def ym_index(ym: str) -> int:
    y, m = ym.split("-")
    return int(y) * 12 + int(m) - 1


def ym_str(idx: int) -> str:
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


@dataclass
class Gap:
    start_ym: str
    end_ym: str
    months: int


@dataclass
class GapResult:
    gaps: list[Gap]
    unclear: list[str]  # 기간이 불명확해 계산에서 뺀 항목
    reference_ym: str  # 마지막 공백 계산 기준(지원일, 없으면 카드 생성일)


def compute_gaps(
    educations: list[CardEducation],
    activities: list[CardActivity],
    careers: list[CardCareer],
    reference: date,
) -> GapResult:
    """spec 3장 공백 기간 계산 규칙.

    학교·교육기관·회사·3개월 이상 아르바이트 중 어디에도 속하지 않은 기간을 공백으로 본다.
    기간이 겹치면 합치고, 3개월 이상인 공백만 돌려준다. 시작·종료가 불명확한 항목은 따로 모은다.
    마지막 소속 이후 기준월(지원일) 전까지의 기간도 공백으로 본다.
    """
    ref = reference.year * 12 + reference.month - 1
    periods: list[tuple[int, int]] = []
    unclear: list[str] = []

    for e in educations:
        if e.start_ym and e.graduated_ym:
            periods.append((ym_index(e.start_ym), ym_index(e.graduated_ym)))
        else:
            unclear.append(f"학력: {e.school}")
    for a in activities:
        if a.kind != "training":
            continue  # 특별활동은 소속 기간으로 보지 않는다
        if a.start_ym and a.end_ym:
            periods.append((ym_index(a.start_ym), ym_index(a.end_ym)))
        else:
            unclear.append(f"교육기관: {a.name}")
    for c in careers:
        end = ref if c.is_current else (ym_index(c.end_ym) if c.end_ym else None)
        if not c.start_ym or end is None:
            unclear.append(f"경력: {c.company}")
            continue
        start = ym_index(c.start_ym)
        if c.is_parttime and end - start + 1 < PARTTIME_MIN_MONTHS:
            continue
        periods.append((start, end))

    periods = sorted(p for p in periods if p[0] <= p[1])
    merged: list[list[int]] = []
    for s, e in periods:
        if merged and s <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])

    gaps: list[Gap] = []
    bounds = [(merged[i][1], merged[i + 1][0]) for i in range(len(merged) - 1)]
    if merged and merged[-1][1] < ref:
        bounds.append((merged[-1][1], ref))
    for prev_end, next_start in bounds:
        months = next_start - prev_end - 1
        if months >= GAP_MIN_MONTHS:
            gaps.append(Gap(ym_str(prev_end + 1), ym_str(next_start - 1), months))
    return GapResult(gaps=gaps, unclear=unclear, reference_ym=ym_str(ref))


def gap_reference(card: Card) -> date:
    if card.applied_on:
        return card.applied_on
    return card.created_at.astimezone(timeutil.KST).date() if card.created_at else timeutil.today()


def sort_careers_latest_first(careers: list[CardCareer]) -> list[CardCareer]:
    """spec 3장: 경력은 최신순. 재직 중 → 종료월 → 시작월 순으로 내림차순."""
    return sorted(
        careers,
        key=lambda c: (c.is_current, c.end_ym or ("9999-12" if c.is_current else ""), c.start_ym or ""),
        reverse=True,
    )


def sort_educations_latest_first(educations: list[CardEducation]) -> list[CardEducation]:
    return sorted(educations, key=lambda e: (e.graduated_ym or "", e.start_ym or ""), reverse=True)


def add_system_event(db: Session, card: Card, actor: User | None, title: str, content: str | None, data: dict) -> CardEvent:
    ev = CardEvent(
        card_id=card.id,
        kind=EVENT_SYSTEM,
        occurred_on=timeutil.today(),
        title=title,
        content=content,
        data=data,
        created_by_id=actor.id if actor else None,
    )
    db.add(ev)
    return ev


def status_change_title(before: str, after: str) -> str:
    return f"상태 변경: {STATUS_LABEL[before]} → {STATUS_LABEL[after]}"
