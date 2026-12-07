"""계정 관련 공통 로직: 일회용 토큰, 안내 메일, 마지막 관리자 보호."""
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.models import (
    PURPOSE_INVITE,
    PURPOSE_RESET,
    ROLE_ADMIN,
    STATUS_ACTIVE,
    OneTimeToken,
    User,
)
from app.common.mailer import send_mail
from app.common.security import hash_token, new_token
from app.common.timeutil import utcnow
from app.config import get_settings


def normalize_email(email: str) -> str:
    return email.strip().lower()


def issue_token(db: Session, user: User, purpose: str) -> str:
    """새 토큰을 만들고 같은 용도의 이전 미사용 토큰은 모두 무효화한다."""
    s = get_settings()
    now = utcnow()
    for old in db.scalars(
        select(OneTimeToken).where(
            OneTimeToken.user_id == user.id,
            OneTimeToken.purpose == purpose,
            OneTimeToken.used_at.is_(None),
        )
    ):
        old.used_at = now
    hours = s.invite_valid_hours if purpose == PURPOSE_INVITE else s.reset_valid_hours
    raw = new_token()
    db.add(
        OneTimeToken(
            user_id=user.id, purpose=purpose, token_hash=hash_token(raw), expires_at=now + timedelta(hours=hours)
        )
    )
    db.flush()
    return raw


def find_valid_token(db: Session, raw: str, purpose: str) -> OneTimeToken:
    tok = db.scalar(select(OneTimeToken).where(OneTimeToken.token_hash == hash_token(raw or "")))
    if tok is None or tok.purpose != purpose or tok.used_at is not None or tok.expires_at <= utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "링크가 만료되었거나 이미 사용되었습니다. 관리자에게 새 링크를 요청하세요.")
    return tok


def invite_link(raw: str) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/invite/{raw}"


def reset_link(raw: str) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/reset/{raw}"


def send_invite_mail(user: User, raw: str) -> bool:
    s = get_settings()
    role = "관리자" if user.is_admin else "사용자"
    body = (
        f"{user.name}님, 인사카드 {role} 계정에 초대되었습니다.\n\n"
        f"아래 링크에서 비밀번호를 설정하면 로그인할 수 있습니다. 링크는 {s.invite_valid_hours}시간 동안 유효합니다.\n\n"
        f"{invite_link(raw)}\n\n"
        "본인이 요청하지 않았다면 이 메일을 무시하세요."
    )
    return send_mail(user.email, "계정 초대", body)


def send_reset_mail(user: User, raw: str) -> bool:
    s = get_settings()
    body = (
        f"{user.name}님, 비밀번호 재설정 링크입니다. {s.reset_valid_hours}시간 동안 유효합니다.\n\n"
        f"{reset_link(raw)}\n\n"
        "본인이 요청하지 않았다면 이 메일을 무시하세요. 비밀번호는 바뀌지 않습니다."
    )
    return send_mail(user.email, "비밀번호 재설정", body)


def active_admins(db: Session, lock: bool = False) -> list[User]:
    q = select(User).where(User.role == ROLE_ADMIN, User.status == STATUS_ACTIVE).order_by(User.id)
    if lock:
        q = q.with_for_update()
    return list(db.scalars(q))


def notify_admins(db: Session, subject: str, body: str) -> bool:
    emails = [u.email for u in active_admins(db)]
    return send_mail(emails, subject, body)


def ensure_not_last_admin(db: Session, target: User) -> None:
    """활성 관리자를 강등·비활성화하기 전에 호출. 남는 활성 관리자가 없으면 거부한다."""
    if not (target.is_admin and target.status == STATUS_ACTIVE):
        return
    admins = active_admins(db, lock=True)  # 동시에 서로를 강등하는 경쟁 상태 방지
    if not any(a.id != target.id for a in admins):
        raise HTTPException(status.HTTP_409_CONFLICT, "마지막 관리자는 삭제하거나 강등할 수 없습니다.")


def count_users(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User)) or 0
