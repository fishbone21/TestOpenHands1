"""세션 쿠키, CSRF, 인증 의존성."""
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.models import STATUS_ACTIVE, LoginSession, User
from app.common.security import hash_token, new_token
from app.common.timeutil import utcnow
from app.config import get_settings
from app.db import get_db
from app.ops import audit

SESSION_COOKIE = "insacard_session"
CSRF_COOKIE = "insacard_csrf"
CSRF_HEADER = "X-CSRF-Token"


def client_ip(request: Request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else None


def start_session(db: Session, response: Response, user: User, mfa_passed: bool, ip: str | None) -> LoginSession:
    token = new_token()
    sess = LoginSession(user_id=user.id, token_hash=hash_token(token), mfa_passed=mfa_passed, ip=ip)
    db.add(sess)
    db.flush()
    s = get_settings()
    response.set_cookie(
        SESSION_COOKIE, token, httponly=True, secure=s.cookie_secure, samesite="strict", path="/"
    )
    return sess


def end_session(db: Session, response: Response, sess: LoginSession | None) -> None:
    if sess is not None:
        db.delete(sess)
    response.delete_cookie(SESSION_COOKIE, path="/")


def revoke_all_sessions(db: Session, user: User) -> None:
    for sess in db.scalars(select(LoginSession).where(LoginSession.user_id == user.id)):
        db.delete(sess)


def _load_session(request: Request, db: Session) -> LoginSession | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    sess = db.scalar(select(LoginSession).where(LoginSession.token_hash == hash_token(token)))
    if sess is None:
        return None
    now = utcnow()
    idle = timedelta(minutes=get_settings().session_idle_minutes)
    if now - sess.last_seen_at > idle or sess.user.status != STATUS_ACTIVE:
        user = sess.user
        db.delete(sess)
        db.commit()
        if sess.mfa_passed:
            audit.record_access(audit.AUTO_LOGOUT, user=user)
        return None
    sess.last_seen_at = now
    db.commit()
    if sess.mfa_passed:
        # 감사 로그에 남길 사용자(미들웨어가 응답 뒤에 읽는다)
        request.state.audit_user = (sess.user.id, sess.user.name, sess.user.email)
        audit.set_user(sess.user)
    return sess


def optional_session(request: Request, db: Session = Depends(get_db)) -> LoginSession | None:
    return _load_session(request, db)


def pending_session(request: Request, db: Session = Depends(get_db)) -> LoginSession:
    """비밀번호는 통과했지만 OTP 단계가 남은 세션(또는 완료된 세션)."""
    sess = _load_session(request, db)
    if sess is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "로그인이 필요합니다.")
    return sess


def current_session(request: Request, db: Session = Depends(get_db)) -> LoginSession:
    sess = _load_session(request, db)
    if sess is None or not sess.mfa_passed:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "로그인이 필요합니다.")
    return sess


def current_user(sess: LoginSession = Depends(current_session)) -> User:
    return sess.user


def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "관리자만 사용할 수 있습니다.")
    return user
