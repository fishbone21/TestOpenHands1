"""인증 API: 로그인·로그아웃, 2단계 인증, 초대 수락, 비밀번호 재설정."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.models import PURPOSE_INVITE, PURPOSE_RESET, STATUS_ACTIVE, STATUS_INVITED, LoginSession, User
from app.admin.service import (
    find_valid_token,
    issue_token,
    normalize_email,
    send_reset_mail,
)
from app.auth import schemas as sc
from app.auth.sessions import (
    client_ip,
    current_session,
    current_user,
    end_session,
    optional_session,
    pending_session,
    revoke_all_sessions,
    start_session,
)
from app.common.crypto import decrypt, encrypt
from app.common.security import (
    hash_password,
    new_totp_secret,
    password_policy_error,
    qr_svg_data_uri,
    totp_uri,
    verify_password,
    verify_totp,
)
from app.common.timeutil import utcnow
from app.config import get_settings
from app.db import get_db
from app.ops import audit, sysconf

router = APIRouter(prefix="/api", tags=["auth"])

BAD_LOGIN = "이메일 또는 비밀번호가 올바르지 않습니다."


def _locked_message(user: User) -> str:
    minutes = max(1, int((user.locked_until - utcnow()).total_seconds() // 60) + 1)
    return f"로그인 {get_settings().login_max_failures}회 실패로 계정이 잠겼습니다. 약 {minutes}분 후 다시 시도하세요."


def _is_locked(user: User) -> bool:
    return user.locked_until is not None and user.locked_until > utcnow()


def _register_failure(db: Session, user: User) -> None:
    s = get_settings()
    user.failed_login_count += 1
    if user.failed_login_count >= s.login_max_failures:
        user.locked_until = utcnow() + timedelta(minutes=s.login_lock_minutes)
        user.failed_login_count = 0
        revoke_all_sessions(db, user)
    db.commit()


def _check_new_password(password: str) -> None:
    err = password_policy_error(password)
    if err:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, err)


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/public/config", response_model=sc.PublicConfigOut)
def public_config():
    s = get_settings()
    conf = sysconf.current()
    return sc.PublicConfigOut(
        app_name=s.app_name,
        app_version=s.app_version,
        login_warning=conf.login_warning,
        footer_notice=conf.footer_notice,
        session_idle_minutes=s.session_idle_minutes,
    )


# ---------------------------------------------------------------- 로그인


@router.post("/auth/login", response_model=sc.LoginOut)
def login(
    body: sc.LoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    existing: LoginSession | None = Depends(optional_session),
):
    email = normalize_email(body.email)
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and _is_locked(user):
        audit.record_access(audit.LOGIN_LOCKED, user=user)
        raise HTTPException(status.HTTP_423_LOCKED, _locked_message(user))
    password_ok = verify_password(user.password_hash if user else None, body.password)
    if user is None or user.status != STATUS_ACTIVE or not password_ok:
        if user is not None and user.status == STATUS_ACTIVE:
            _register_failure(db, user)
            if _is_locked(user):
                audit.record_access(audit.LOGIN_LOCKED, user=user)
                raise HTTPException(status.HTTP_423_LOCKED, _locked_message(user))
        audit.record_access(audit.LOGIN_FAILURE, user=user, user_email=None if user else email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, BAD_LOGIN)

    if existing is not None:
        db.delete(existing)
    user.failed_login_count = 0
    user.locked_until = None
    needs_mfa = user.totp_enabled or user.is_admin
    start_session(db, response, user, mfa_passed=not needs_mfa, ip=client_ip(request))
    if not needs_mfa:
        user.last_login_at = utcnow()
    db.commit()
    if not needs_mfa:
        audit.record_access(audit.LOGIN_SUCCESS, user=user)
        return sc.LoginOut(next="done")
    return sc.LoginOut(next="totp" if user.totp_enabled else "totp_setup")


@router.post("/auth/login/totp", response_model=sc.LoginOut)
def login_totp(
    body: sc.CodeIn, response: Response, db: Session = Depends(get_db), sess: LoginSession = Depends(pending_session)
):
    user = sess.user
    if sess.mfa_passed:
        return sc.LoginOut(next="done")
    if not user.totp_enabled or not user.totp_secret_enc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "OTP 등록이 필요합니다.")
    if _is_locked(user):
        audit.record_access(audit.LOGIN_LOCKED, user=user)
        raise HTTPException(status.HTTP_423_LOCKED, _locked_message(user))
    if not verify_totp(decrypt(user.totp_secret_enc), body.code):
        _register_failure(db, user)
        if _is_locked(user):
            response.delete_cookie("insacard_session", path="/")
            audit.record_access(audit.LOGIN_LOCKED, user=user)
            raise HTTPException(status.HTTP_423_LOCKED, _locked_message(user))
        audit.record_access(audit.LOGIN_FAILURE, user=user)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "OTP 코드가 올바르지 않습니다.")
    user.failed_login_count = 0
    user.last_login_at = utcnow()
    sess.mfa_passed = True
    db.commit()
    audit.record_access(audit.LOGIN_SUCCESS, user=user)
    return sc.LoginOut(next="done")


@router.post("/auth/login/totp-setup/start", response_model=sc.TotpSetupOut)
def login_totp_setup_start(db: Session = Depends(get_db), sess: LoginSession = Depends(pending_session)):
    """관리자가 OTP 없이 처음 로그인했을 때 OTP 앱 등록용 QR을 만든다."""
    user = sess.user
    if sess.mfa_passed or user.totp_enabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "이미 OTP가 등록되어 있습니다.")
    secret = new_totp_secret()
    sess.pending_totp_secret_enc = encrypt(secret)
    db.commit()
    uri = totp_uri(secret, user.email)
    return sc.TotpSetupOut(secret=secret, otpauth_uri=uri, qr_svg=qr_svg_data_uri(uri))


@router.post("/auth/login/totp-setup/confirm", response_model=sc.LoginOut)
def login_totp_setup_confirm(
    body: sc.CodeIn, db: Session = Depends(get_db), sess: LoginSession = Depends(pending_session)
):
    user = sess.user
    if sess.mfa_passed or user.totp_enabled or not sess.pending_totp_secret_enc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "OTP 등록을 처음부터 다시 시작하세요.")
    secret = decrypt(sess.pending_totp_secret_enc)
    if not verify_totp(secret, body.code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "OTP 코드가 올바르지 않습니다. 앱에 표시된 6자리 숫자를 입력하세요.")
    user.totp_secret_enc = encrypt(secret)
    user.totp_enabled = True
    user.last_login_at = utcnow()
    sess.pending_totp_secret_enc = None
    sess.mfa_passed = True
    db.commit()
    audit.record_access(audit.LOGIN_SUCCESS, user=user)
    return sc.LoginOut(next="done")


@router.post("/auth/logout", status_code=204)
def logout(response: Response, db: Session = Depends(get_db), sess: LoginSession | None = Depends(optional_session)):
    user = sess.user if (sess is not None and sess.mfa_passed) else None
    end_session(db, response, sess)
    db.commit()
    if user is not None:
        audit.record_access(audit.LOGOUT, user=user)
    response.status_code = 204
    return response


# ---------------------------------------------------------------- 내 계정


@router.get("/auth/me", response_model=sc.MeOut)
def me(user: User = Depends(current_user)):
    return sc.MeOut(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        totp_enabled=user.totp_enabled,
        last_login_at=user.last_login_at,
    )


@router.post("/auth/me/password", status_code=204)
def change_password(
    body: sc.PasswordChangeIn,
    db: Session = Depends(get_db),
    sess: LoginSession = Depends(current_session),
):
    user = sess.user
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "현재 비밀번호가 올바르지 않습니다.")
    _check_new_password(body.new_password)
    user.password_hash = hash_password(body.new_password)
    # 다른 기기의 세션은 끊고 현재 세션만 남긴다
    for other in db.scalars(select(LoginSession).where(LoginSession.user_id == user.id, LoginSession.id != sess.id)):
        db.delete(other)
    db.commit()
    return Response(status_code=204)


@router.post("/auth/me/totp/start", response_model=sc.TotpSetupOut)
def my_totp_start(db: Session = Depends(get_db), sess: LoginSession = Depends(current_session)):
    """사용자(선택)용 OTP 등록 시작."""
    user = sess.user
    if user.totp_enabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "이미 OTP가 등록되어 있습니다.")
    secret = new_totp_secret()
    sess.pending_totp_secret_enc = encrypt(secret)
    db.commit()
    uri = totp_uri(secret, user.email)
    return sc.TotpSetupOut(secret=secret, otpauth_uri=uri, qr_svg=qr_svg_data_uri(uri))


@router.post("/auth/me/totp/confirm", status_code=204)
def my_totp_confirm(body: sc.CodeIn, db: Session = Depends(get_db), sess: LoginSession = Depends(current_session)):
    user = sess.user
    if user.totp_enabled or not sess.pending_totp_secret_enc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "OTP 등록을 처음부터 다시 시작하세요.")
    secret = decrypt(sess.pending_totp_secret_enc)
    if not verify_totp(secret, body.code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "OTP 코드가 올바르지 않습니다.")
    user.totp_secret_enc = encrypt(secret)
    user.totp_enabled = True
    sess.pending_totp_secret_enc = None
    db.commit()
    return Response(status_code=204)


@router.post("/auth/me/totp/disable", status_code=204)
def my_totp_disable(body: sc.DisableTotpIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.is_admin:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "관리자는 2단계 인증을 끌 수 없습니다.")
    if not verify_password(user.password_hash, body.password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "비밀번호가 올바르지 않습니다.")
    user.totp_enabled = False
    user.totp_secret_enc = None
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- 초대 수락


@router.get("/auth/invite/{token}", response_model=sc.TokenInfoOut)
def invite_info(token: str, db: Session = Depends(get_db)):
    tok = find_valid_token(db, token, PURPOSE_INVITE)
    if tok.user.status != STATUS_INVITED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "이미 사용된 초대 링크입니다.")
    return sc.TokenInfoOut(name=tok.user.name, email=tok.user.email)


@router.post("/auth/invite/accept", status_code=204)
def invite_accept(body: sc.PasswordSetIn, db: Session = Depends(get_db)):
    tok = find_valid_token(db, body.token, PURPOSE_INVITE)
    user = tok.user
    if user.status != STATUS_INVITED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "이미 사용된 초대 링크입니다.")
    _check_new_password(body.password)
    user.password_hash = hash_password(body.password)
    user.status = STATUS_ACTIVE
    tok.used_at = utcnow()
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- 비밀번호 재설정


@router.post("/auth/password-reset/request", status_code=202)
def password_reset_request(body: sc.ResetRequestIn, db: Session = Depends(get_db)):
    """로그인 화면의 '비밀번호 재설정'. 계정 존재 여부를 노출하지 않도록 항상 같은 응답을 준다."""
    user = db.scalar(select(User).where(User.email == normalize_email(body.email)))
    if user is not None and user.status == STATUS_ACTIVE:
        raw = issue_token(db, user, PURPOSE_RESET)
        db.commit()
        send_reset_mail(user, raw)
    return {"detail": "등록된 계정이면 재설정 메일을 보냈습니다. 메일함을 확인하세요."}


@router.get("/auth/password-reset/{token}", response_model=sc.TokenInfoOut)
def password_reset_info(token: str, db: Session = Depends(get_db)):
    tok = find_valid_token(db, token, PURPOSE_RESET)
    return sc.TokenInfoOut(name=tok.user.name, email=tok.user.email)


@router.post("/auth/password-reset/confirm", status_code=204)
def password_reset_confirm(body: sc.PasswordSetIn, db: Session = Depends(get_db)):
    tok = find_valid_token(db, body.token, PURPOSE_RESET)
    user = tok.user
    if user.status != STATUS_ACTIVE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "비활성화된 계정입니다. 관리자에게 문의하세요.")
    _check_new_password(body.password)
    user.password_hash = hash_password(body.password)
    user.failed_login_count = 0
    user.locked_until = None
    tok.used_at = utcnow()
    revoke_all_sessions(db, user)
    db.commit()
    return Response(status_code=204)
