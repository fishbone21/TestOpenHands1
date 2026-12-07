from datetime import datetime

from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field


def _check_email(v: str) -> str:
    from app.common.security import is_valid_email

    v = v.strip().lower()
    if not is_valid_email(v):
        raise ValueError("이메일 형식이 올바르지 않습니다.")
    return v


Email = Annotated[str, AfterValidator(_check_email)]


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class CodeIn(BaseModel):
    code: str = Field(max_length=10)


class LoginOut(BaseModel):
    # done: 로그인 완료 / totp: OTP 코드 입력 필요 / totp_setup: 관리자 OTP 최초 등록 필요
    next: str


class TotpSetupOut(BaseModel):
    secret: str
    otpauth_uri: str
    qr_svg: str


class PasswordSetIn(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=200)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class ResetRequestIn(BaseModel):
    email: Email


class TokenInfoOut(BaseModel):
    name: str
    email: str


class MeOut(BaseModel):
    id: int
    name: str
    email: str
    role: str
    totp_enabled: bool
    last_login_at: datetime | None


class PublicConfigOut(BaseModel):
    app_name: str
    app_version: str
    login_warning: str
    footer_notice: str
    session_idle_minutes: int


class DisableTotpIn(BaseModel):
    password: str = Field(max_length=200)
