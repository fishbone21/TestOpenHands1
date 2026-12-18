"""admin 앱 모델: 사용자 계정, 일회용 토큰(초대·비밀번호 재설정), 로그인 세션."""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

ROLE_ADMIN = "admin"
# v0.2부터 계정은 관리자 한 종류뿐이다(spec 1장). 예전 "user" 역할 계정은 0003 마이그레이션에서 비활성화했다
ROLE_USER = "user"

STATUS_INVITED = "invited"  # 초대 메일 발송, 비밀번호 미설정
STATUS_ACTIVE = "active"
STATUS_DISABLED = "disabled"  # 비활성화(삭제 대신). 기록 보존을 위해 계정은 남긴다

PURPOSE_INVITE = "invite"
PURPOSE_RESET = "reset"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(10), default=ROLE_ADMIN)
    status: Mapped[str] = mapped_column(String(10), default=STATUS_INVITED)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # OTP 비밀값은 암호화해서 저장한다(common.crypto)
    totp_secret_enc: Mapped[str | None] = mapped_column(String(255), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    sessions: Mapped[list["LoginSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN


class OneTimeToken(Base):
    """초대·비밀번호 재설정 링크. 토큰 원문은 저장하지 않고 SHA-256 해시만 저장한다."""

    __tablename__ = "one_time_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(10))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship()


class LoginSession(Base):
    """서버 측 세션. 쿠키에는 토큰 원문, DB에는 해시만 둔다."""

    __tablename__ = "login_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # 비밀번호는 통과했지만 OTP 확인(또는 관리자 OTP 최초 등록)이 남은 상태면 False
    mfa_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    # 로그인 2단계 중 OTP 등록용 임시 비밀값(암호화)
    pending_totp_secret_enc: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")
