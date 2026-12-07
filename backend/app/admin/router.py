"""설정 > 사용자 관리 API (관리자 전용)."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.models import (
    PURPOSE_INVITE,
    PURPOSE_RESET,
    ROLE_ADMIN,
    ROLE_USER,
    STATUS_ACTIVE,
    STATUS_DISABLED,
    STATUS_INVITED,
    User,
)
from app.admin.service import (
    ensure_not_last_admin,
    invite_link,
    issue_token,
    normalize_email,
    notify_admins,
    reset_link,
    send_invite_mail,
    send_reset_mail,
)
from app.auth.schemas import Email
from app.auth.sessions import require_admin, revoke_all_sessions
from app.common.mailer import send_mail
from app.common.timeutil import utcnow
from app.db import get_db

router = APIRouter(prefix="/api/admin/users", tags=["admin"])

ROLE_LABEL = {ROLE_ADMIN: "관리자", ROLE_USER: "사용자"}


class UserOut(BaseModel):
    id: int
    name: str
    email: str
    role: str
    status: str
    totp_enabled: bool
    locked: bool
    last_login_at: datetime | None
    created_at: datetime


class InviteIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: Email
    role: Literal["admin", "user"] = "user"


class RoleIn(BaseModel):
    role: Literal["admin", "user"]


class MailResultOut(BaseModel):
    user: UserOut
    mail_sent: bool
    # 메일 발송에 실패했을 때만 링크를 돌려준다. 관리자가 직접 전달할 수 있게 하기 위함
    link: str | None = None


def _out(u: User) -> UserOut:
    return UserOut(
        id=u.id,
        name=u.name,
        email=u.email,
        role=u.role,
        status=u.status,
        totp_enabled=u.totp_enabled,
        locked=bool(u.locked_until and u.locked_until > utcnow()),
        last_login_at=u.last_login_at,
        created_at=u.created_at,
    )


def _get(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "사용자를 찾을 수 없습니다.")
    return user


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    users = db.scalars(select(User).order_by(User.role, User.name))
    return [_out(u) for u in users]


@router.post("", response_model=MailResultOut, status_code=201)
def invite_user(body: InviteIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    email = normalize_email(str(body.email))
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "이미 등록된 이메일입니다.")
    user = User(email=email, name=body.name.strip(), role=body.role, status=STATUS_INVITED)
    db.add(user)
    db.flush()
    raw = issue_token(db, user, PURPOSE_INVITE)
    db.commit()
    db.refresh(user)
    sent = send_invite_mail(user, raw)
    if user.is_admin:
        notify_admins(
            db,
            "관리자 추가 알림",
            f"{actor.name}({actor.email}) 님이 {user.name}({user.email}) 님을 관리자로 초대했습니다.\n"
            "본인이 알지 못하는 변경이라면 즉시 확인하세요.",
        )
    return MailResultOut(user=_out(user), mail_sent=sent, link=None if sent else invite_link(raw))


@router.post("/{user_id}/resend-invite", response_model=MailResultOut)
def resend_invite(user_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    user = _get(db, user_id)
    if user.status != STATUS_INVITED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "초대 대기 중인 사용자만 다시 보낼 수 있습니다.")
    raw = issue_token(db, user, PURPOSE_INVITE)
    db.commit()
    sent = send_invite_mail(user, raw)
    return MailResultOut(user=_out(user), mail_sent=sent, link=None if sent else invite_link(raw))


@router.post("/{user_id}/send-reset", response_model=MailResultOut)
def send_reset(user_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    user = _get(db, user_id)
    if user.status != STATUS_ACTIVE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "활성 사용자에게만 재설정 링크를 보낼 수 있습니다.")
    raw = issue_token(db, user, PURPOSE_RESET)
    db.commit()
    sent = send_reset_mail(user, raw)
    return MailResultOut(user=_out(user), mail_sent=sent, link=None if sent else reset_link(raw))


@router.patch("/{user_id}/role", response_model=UserOut)
def change_role(user_id: int, body: RoleIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    user = _get(db, user_id)
    if user.role == body.role:
        return _out(user)
    if user.is_admin and body.role == ROLE_USER:
        ensure_not_last_admin(db, user)
    before = ROLE_LABEL[user.role]
    user.role = body.role
    # 권한이 바뀌면 다시 로그인하게 한다(새 관리자는 OTP 등록부터)
    revoke_all_sessions(db, user)
    db.commit()
    notify_admins(
        db,
        "관리자 권한 변경 알림",
        f"{actor.name}({actor.email}) 님이 {user.name}({user.email}) 님의 역할을 "
        f"{before}에서 {ROLE_LABEL[user.role]}(으)로 바꿨습니다.",
    )
    if body.role == ROLE_USER:
        # 강등된 본인에게도 알린다(이미 관리자 목록에서 빠졌으므로 별도 발송)
        send_mail(user.email, "관리자 권한 변경 알림", f"{actor.name} 님이 회원님의 역할을 사용자로 바꿨습니다.")
    return _out(user)


@router.post("/{user_id}/disable", response_model=UserOut)
def disable_user(user_id: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """비활성화. spec 7장에 따라 계정은 삭제하지 않고 모든 접근을 막는다(이 단계에서의 '삭제')."""
    user = _get(db, user_id)
    if user.status == STATUS_DISABLED:
        return _out(user)
    was_admin = user.is_admin and user.status == STATUS_ACTIVE
    ensure_not_last_admin(db, user)
    user.status = STATUS_DISABLED
    revoke_all_sessions(db, user)
    db.commit()
    if was_admin:
        notify_admins(
            db,
            "관리자 비활성화 알림",
            f"{actor.name}({actor.email}) 님이 관리자 {user.name}({user.email}) 님을 비활성화했습니다.",
        )
    return _out(user)


@router.post("/{user_id}/enable", response_model=UserOut)
def enable_user(user_id: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    user = _get(db, user_id)
    if user.status != STATUS_DISABLED:
        return _out(user)
    user.status = STATUS_ACTIVE if user.password_hash else STATUS_INVITED
    db.commit()
    if user.is_admin:
        notify_admins(
            db,
            "관리자 추가 알림",
            f"{actor.name}({actor.email}) 님이 관리자 {user.name}({user.email}) 님을 다시 활성화했습니다.",
        )
    return _out(user)


@router.post("/{user_id}/reset-totp", response_model=UserOut)
def reset_totp(user_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """휴대폰 분실 등으로 OTP를 다시 등록해야 할 때. 관리자는 다음 로그인 때 다시 등록한다."""
    user = _get(db, user_id)
    user.totp_enabled = False
    user.totp_secret_enc = None
    revoke_all_sessions(db, user)
    db.commit()
    return _out(user)
