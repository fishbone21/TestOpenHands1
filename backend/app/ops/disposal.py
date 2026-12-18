"""파기 대상(spec 2장): 퇴사 후 보관 기간이 지난 카드. 파기는 관리자가 카드 화면에서 직접 실행한다."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.card.models import ST_LEFT, Card
from app.card.service import disposal_due_on, last_left_on
from app.common import timeutil


def disposal_targets(db: Session, on: date | None = None) -> list[dict]:
    on = on or timeutil.today()
    out = []
    for card in db.scalars(select(Card).where(Card.status == ST_LEFT)):
        due = disposal_due_on(card)
        if due is not None and due <= on:
            out.append(
                {
                    "card_id": card.id,
                    "name": card.name,
                    "employee_no": card.employee_no,
                    "department": card.department,
                    "left_on": last_left_on(card),
                    "due_on": due,
                    "overdue_days": (on - due).days,
                }
            )
    out.sort(key=lambda r: r["due_on"])
    return out
