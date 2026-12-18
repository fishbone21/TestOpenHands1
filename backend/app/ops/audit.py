"""감사 로그(spec 8장).

- 로그인 성공·실패·잠금·로그아웃·자동 로그아웃, 허용 IP 밖 접속 시도
- 카드 조회, 수정, 삭제·파기, 파일 열람·다운로드, 연봉 표시, 상담 상세 열람
- 계정 변경, 설정 변경
기록 항목: 사용자, 일시, 대상 카드, 행위, 접속 IP. 금액·상담 내용은 남기지 않는다.
누구도 수정·삭제할 수 없도록 DB 트리거로 막는다. 보관 기간(기본 3년)이 지난 기록만 예약 작업이 지운다.

기록은 요청 처리와 별도의 DB 세션으로 바로 저장한다(요청이 롤백돼도 로그는 남는다).
"""
import logging
from contextvars import ContextVar
from datetime import datetime, timedelta

from sqlalchemy import DDL, BigInteger, DateTime, Integer, String, event, func, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.common import timeutil
from app.db import Base, SessionLocal

log = logging.getLogger("insacard.audit")

# 분류(감사 로그 화면 필터)
CAT_ACCESS = "access"  # 로그인·로그아웃·IP 차단
CAT_VIEW = "view"  # 카드 조회, 파일 열람, 연봉 표시, 상담 열람
CAT_CHANGE = "change"  # 카드 내용 수정
CAT_DELETE = "delete"  # 삭제·파기
CAT_ACCOUNT = "account"  # 계정 변경
CAT_SETTINGS = "settings"  # 설정 변경
CAT_SYSTEM = "system"  # 백업·알림 등 예약 작업
CATEGORY_LABEL = {
    CAT_ACCESS: "접속",
    CAT_VIEW: "열람",
    CAT_CHANGE: "수정",
    CAT_DELETE: "삭제·파기",
    CAT_ACCOUNT: "계정",
    CAT_SETTINGS: "설정",
    CAT_SYSTEM: "시스템",
}

# 접속 기록 행위
LOGIN_SUCCESS = "login_success"
LOGIN_FAILURE = "login_failure"
LOGIN_LOCKED = "login_locked"
LOGOUT = "logout"
AUTO_LOGOUT = "auto_logout"
IP_BLOCKED = "ip_blocked"
ACCESS_ACTIONS = (LOGIN_SUCCESS, LOGIN_FAILURE, LOGIN_LOCKED, LOGOUT, AUTO_LOGOUT, IP_BLOCKED)
ACCESS_LABEL = {
    LOGIN_SUCCESS: "로그인 성공",
    LOGIN_FAILURE: "로그인 실패",
    LOGIN_LOCKED: "계정 잠금",
    LOGOUT: "로그아웃",
    AUTO_LOGOUT: "자동 로그아웃",
    IP_BLOCKED: "허용되지 않은 IP 접속 시도",
}

FLAG_NEW_IP = "new_ip"


class AuditLog(Base):
    """사용자·카드는 FK 없이 값으로 남긴다(계정 비활성화·카드 파기 뒤에도 기록 유지)."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    user_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    user_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    category: Mapped[str] = mapped_column(String(20), index=True)
    action: Mapped[str] = mapped_column(String(40), index=True)
    label: Mapped[str] = mapped_column(String(200))  # 화면에 보일 행위 설명(금액·내용 없음)
    card_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    target: Mapped[str | None] = mapped_column(String(200), nullable=True)  # 예: "상담 #12", "계정 #3"
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    flags: Mapped[str | None] = mapped_column(String(60), nullable=True)  # new_ip 등


# 수정·삭제 금지 트리거. 보관 기간이 지난 기록 정리(purge)만 세션 변수로 허용한다.
IMMUTABLE_DDL = """
CREATE OR REPLACE FUNCTION audit_logs_immutable() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' AND current_setting('insacard.audit_purge', true) = 'on' THEN
    RETURN OLD;
  END IF;
  RAISE EXCEPTION '감사 로그는 수정하거나 삭제할 수 없습니다.';
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS audit_logs_no_change ON audit_logs;
CREATE TRIGGER audit_logs_no_change BEFORE UPDATE OR DELETE ON audit_logs
  FOR EACH ROW EXECUTE FUNCTION audit_logs_immutable();
DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs;
CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs
  FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_immutable();
"""
event.listen(AuditLog.__table__, "after_create", DDL(IMMUTABLE_DDL))
event.listen(
    AuditLog.__table__,
    "before_drop",
    DDL("DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs; DROP TRIGGER IF EXISTS audit_logs_no_change ON audit_logs"),
)

# 요청 단위 정보(미들웨어·인증 의존성이 채운다)
request_ip: ContextVar[str | None] = ContextVar("audit_request_ip", default=None)
request_user: ContextVar[tuple[int, str, str] | None] = ContextVar("audit_request_user", default=None)


def set_user(user) -> None:
    """인증된 요청의 사용자(감사 로그에 남길 값)."""
    request_user.set((user.id, user.name, user.email))


def record(
    category: str,
    action: str,
    label: str,
    *,
    user=None,
    user_email: str | None = None,
    card_id: int | None = None,
    target: str | None = None,
    ip: str | None = None,
    flags: str | None = None,
) -> None:
    """감사 로그 한 줄을 별도 세션으로 바로 저장한다. 실패해도 요청은 막지 않고 오류 로그만 남긴다."""
    uid = name = email = None
    if user is not None:
        uid, name, email = user.id, user.name, user.email
    elif request_user.get() is not None:
        uid, name, email = request_user.get()  # type: ignore[misc]
    if user_email and not email:
        email = user_email[:254]
    try:
        with SessionLocal() as s:
            s.add(
                AuditLog(
                    user_id=uid, user_name=name, user_email=email, category=category, action=action, label=label[:200],
                    card_id=card_id, target=(target or None) and target[:200], ip=ip or request_ip.get(), flags=flags,
                )
            )
            s.commit()
    except Exception:
        log.exception("감사 로그 저장 실패: %s %s", category, action)


def record_access(action: str, user=None, user_email: str | None = None, ip: str | None = None) -> None:
    """접속 기록. 처음 보는 IP에서의 로그인 성공이면 new_ip 표시를 붙인다."""
    ip = ip or request_ip.get()
    flags = None
    if action == LOGIN_SUCCESS and user is not None:
        try:
            with SessionLocal() as s:
                seen = s.scalar(
                    select(AuditLog.id).where(
                        AuditLog.user_id == user.id, AuditLog.action == LOGIN_SUCCESS, AuditLog.ip == ip
                    ).limit(1)
                )
            flags = None if seen else FLAG_NEW_IP
        except Exception:
            flags = None
    record(CAT_ACCESS, action, ACCESS_LABEL[action], user=user, user_email=user_email, ip=ip, flags=flags)


def purge(db: Session, years: int) -> int:
    """보관 기간이 지난 기록 삭제(예약 작업 전용)."""
    cutoff = timeutil.utcnow() - timedelta(days=365 * years + years // 4)
    db.execute(text("SET LOCAL insacard.audit_purge = 'on'"))
    n = db.execute(AuditLog.__table__.delete().where(AuditLog.at < cutoff)).rowcount
    db.commit()
    return n or 0
