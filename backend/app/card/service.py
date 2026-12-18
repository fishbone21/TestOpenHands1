"""card 앱 도메인 로직: 시스템 이벤트 기록, 삭제 가능 여부."""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.admin.models import User
from app.card.models import EVENT_SYSTEM, ST_LEFT, STATUS_LABEL, Card, CardEvent
from app.common import timeutil
from app.ops import sysconf

MISTAKE_DELETE_DAYS = 7  # spec 2장: 등록 후 7일 이내, 기록 없는 카드는 잘못 만든 카드로 보고 삭제 허용

# 평가·연봉·상담 기록이 있는지 확인하는 함수들. 각 단계(B·C·D)에서 등록한다
_record_checks: list = []


def register_record_check(fn) -> None:
    """fn(db, card) -> str | None: 기록이 있으면 그 이름(예: "평가")을 돌려준다."""
    _record_checks.append(fn)


def add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 2월 29일
        return d.replace(year=d.year + years, day=28)


def last_left_on(card: Card) -> date | None:
    lefts = [e.left_on for e in card.employments if e.left_on]
    return max(lefts) if lefts else None


def disposal_due_on(card: Card) -> date | None:
    """퇴사 카드가 파기 대상이 되는 날(퇴사일 + 보관 기간)."""
    if card.status != ST_LEFT:
        return None
    left = last_left_on(card)
    return add_years(left, sysconf.current().retention_years_after_leave) if left else None


def delete_blocked_reason(db: Session, card: Card) -> str | None:
    """수동 삭제가 막히는 이유. None이면 삭제할 수 있다(spec 2장)."""
    today = timeutil.today()
    due = disposal_due_on(card)
    if due and due <= today:
        return None
    created = card.created_at.astimezone(timeutil.KST).date() if card.created_at else today
    if today - created <= timedelta(days=MISTAKE_DELETE_DAYS):
        found = [name for fn in _record_checks if (name := fn(db, card))]
        if not found:
            return None
        return f"{', '.join(found)} 기록이 있는 카드는 퇴사 후 {sysconf.current().retention_years_after_leave}년이 지나야 삭제할 수 있습니다."
    years = sysconf.current().retention_years_after_leave
    if due:
        return f"근로 관련 서류 보존 의무로 {due.isoformat()}(퇴사 후 {years}년)부터 삭제할 수 있습니다."
    return f"근로 관련 서류 보존 의무로 퇴사 후 {years}년이 지나야 삭제할 수 있습니다."


def add_system_event(
    db: Session, card: Card, actor: User | None, title: str, content: str | None, data: dict, occurred_on: date | None = None
) -> CardEvent:
    ev = CardEvent(
        card_id=card.id,
        kind=EVENT_SYSTEM,
        occurred_on=occurred_on or timeutil.today(),
        title=title,
        content=content,
        data=data,
        created_by_id=actor.id if actor else None,
    )
    db.add(ev)
    return ev


def status_change_title(before: str, after: str) -> str:
    return f"상태 변경: {STATUS_LABEL[before]} → {STATUS_LABEL[after]}"
