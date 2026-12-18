"""설정 > 감사 로그, 파기 대상, 이메일(SMTP), 경고문·허용 IP 화면의 API."""
from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.admin.models import STATUS_ACTIVE, User
from app.auth.sessions import client_ip, require_admin
from app.card.models import DisposalLog
from app.card.router import user_names
from app.common import mailer, timeutil
from app.config import get_settings
from app.db import get_db
from app.ops import audit, sysconf
from app.ops.audit import ACCESS_ACTIONS, ACCESS_LABEL, CATEGORY_LABEL, AuditLog
from app.ops.disposal import disposal_targets

router = APIRouter(prefix="/api", tags=["ops"])

PAGE_SIZE = 100


# ======================= 감사 로그 =======================


class AuditOut(BaseModel):
    id: int
    at: datetime
    user_id: int | None
    user_name: str | None
    user_email: str | None
    category: str
    action: str
    label: str
    card_id: int | None
    target: str | None
    ip: str | None
    flags: str | None


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int
    page: int
    page_size: int
    categories: dict[str, str]
    retention_years: int


def _kst_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timeutil.KST)


@router.get("/audit-logs", response_model=AuditPage)
def list_audit_logs(
    category: str | None = None,
    user: str | None = Query(None, max_length=100),  # 이름·이메일 일부
    card_id: int | None = None,
    ip: str | None = Query(None, max_length=64),
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """감사 로그 조회(관리자만, 읽기 전용). 최신순 100건씩."""
    q = select(AuditLog)
    if category:
        q = q.where(AuditLog.category == category)
    if user:
        like = f"%{user.strip()}%"
        q = q.where(or_(AuditLog.user_name.ilike(like), AuditLog.user_email.ilike(like)))
    if card_id:
        q = q.where(AuditLog.card_id == card_id)
    if ip:
        q = q.where(AuditLog.ip == ip.strip())
    if date_from:
        q = q.where(AuditLog.at >= _kst_start(date_from))
    if date_to:
        q = q.where(AuditLog.at < _kst_start(date_to + timedelta(days=1)))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(AuditLog.at.desc(), AuditLog.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE))
    return AuditPage(
        items=[AuditOut.model_validate(r, from_attributes=True) for r in rows],
        total=total,
        page=page,
        page_size=PAGE_SIZE,
        categories=CATEGORY_LABEL,
        retention_years=sysconf.current().audit_retention_years,
    )


class AccessRow(BaseModel):
    id: int
    at: datetime
    user_name: str | None
    user_email: str | None
    ip: str | None
    action: str
    result: str
    failure: bool  # 실패·잠금
    new_ip: bool  # 처음 보는 IP에서 로그인
    disallowed: bool  # 허용 IP 목록 밖
    highlight: bool


@router.get("/audit-logs/recent-access", response_model=list[AccessRow])
def recent_access(limit: int = Query(10, ge=1, le=50), db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """메인 화면의 최근 접속 기록(전체 관리자 계정)."""
    conf = sysconf.current()
    rows = db.scalars(
        select(AuditLog).where(AuditLog.action.in_(ACCESS_ACTIONS)).order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(limit)
    )
    out = []
    for r in rows:
        failure = r.action in (audit.LOGIN_FAILURE, audit.LOGIN_LOCKED)
        disallowed = r.action == audit.IP_BLOCKED or (conf.ip_allowlist_enabled and not conf.ip_allowed(r.ip))
        new_ip = r.flags == audit.FLAG_NEW_IP
        out.append(
            AccessRow(
                id=r.id, at=r.at, user_name=r.user_name, user_email=r.user_email, ip=r.ip, action=r.action,
                result=ACCESS_LABEL.get(r.action, r.label), failure=failure, new_ip=new_ip, disallowed=disallowed,
                highlight=failure or new_ip or disallowed,
            )
        )
    return out


# ======================= 시스템 설정 =======================

SETTING_LABEL = {
    "smtp_host": "SMTP 서버", "smtp_port": "SMTP 포트", "smtp_user": "SMTP 계정", "smtp_password": "SMTP 비밀번호",
    "smtp_from": "발신 주소", "smtp_starttls": "STARTTLS", "smtp_ssl": "SSL",
    "login_warning": "로그인 경고문", "footer_notice": "하단 보안 문구",
    "ip_allowlist_enabled": "허용 IP 사용", "ip_allowlist": "허용 IP 목록",
    "retention_years_after_leave": "퇴사 후 보관 기간", "audit_retention_years": "감사 로그 보관 기간",
}

Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=254)]


class SystemSettingsIn(BaseModel):
    smtp_host: Line = Field(min_length=1)
    smtp_port: int = Field(ge=1, le=65535)
    smtp_user: Line = ""
    smtp_password: str | None = Field(None, max_length=254)  # None이면 기존 값 유지, ""이면 지움
    smtp_from: Line = Field(min_length=3)
    smtp_starttls: bool = False
    smtp_ssl: bool = False
    login_warning: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    footer_notice: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    ip_allowlist_enabled: bool
    ip_allowlist: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)]] = Field(max_length=200)
    retention_years_after_leave: int = Field(ge=3, le=20)  # 근로기준법상 3년 보존 의무보다 짧게 할 수 없다
    audit_retention_years: int = Field(ge=1, le=20)


class SystemSettingsOut(BaseModel):
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password_set: bool
    smtp_from: str
    smtp_starttls: bool
    smtp_ssl: bool
    login_warning: str
    footer_notice: str
    ip_allowlist_enabled: bool
    ip_allowlist: list[str]
    retention_years_after_leave: int
    audit_retention_years: int
    current_ip: str | None  # 지금 접속한 IP(허용 목록에 넣을지 판단용)
    current_ip_allowed: bool


def _settings_out(request: Request, conf: sysconf.SysConf) -> SystemSettingsOut:
    ip = client_ip(request)
    return SystemSettingsOut(**sysconf.as_public_dict(conf), current_ip=ip, current_ip_allowed=sysconf.ip_in_list(ip, conf.ip_allowlist))


@router.get("/settings/system", response_model=SystemSettingsOut)
def get_system_settings(request: Request, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _settings_out(request, sysconf.load(db))


@router.put("/settings/system", response_model=SystemSettingsOut)
def put_system_settings(
    body: SystemSettingsIn, request: Request, db: Session = Depends(get_db), actor: User = Depends(require_admin)
):
    items = [x for x in body.ip_allowlist if x]
    try:
        sysconf.parse_networks(items)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"허용 IP 형식이 올바르지 않습니다: {e}") from e
    if body.ip_allowlist_enabled:
        if not items:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "허용 IP 목록이 비어 있으면 아무도 접속할 수 없습니다.")
        ip = client_ip(request)
        if not sysconf.ip_in_list(ip, items):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"지금 접속한 IP({ip})가 목록에 없어 저장하면 접속이 끊깁니다. 이 IP나 대역을 먼저 넣으세요.",
            )
    if body.smtp_ssl and body.smtp_starttls:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "SSL과 STARTTLS 중 하나만 고르세요.")
    data = body.model_dump()
    data["ip_allowlist"] = items
    changed = sysconf.save(db, data, actor.id)
    if changed:
        audit.record(
            audit.CAT_SETTINGS, "settings", "시스템 설정 변경: " + ", ".join(SETTING_LABEL.get(k, k) for k in changed), user=actor
        )
    return _settings_out(request, sysconf.load(db))


class TestMailOut(BaseModel):
    ok: bool
    to: str
    error: str | None = None


@router.post("/settings/system/test-mail", response_model=TestMailOut)
def test_mail(actor: User = Depends(require_admin)):
    """저장된 SMTP 설정으로 내 이메일 주소에 시험 메일을 보낸다."""
    try:
        mailer.send_mail(actor.email, "시험 메일", "인사카드 메일 설정이 정상입니다. 이 메일에는 답장하지 않아도 됩니다.", raise_errors=True)
        return TestMailOut(ok=True, to=actor.email)
    except mailer.MailError as e:
        return TestMailOut(ok=False, to=actor.email, error=str(e)[:300])


# ======================= 파기 대상 =======================


class DisposalTargetOut(BaseModel):
    card_id: int
    name: str
    employee_no: str | None
    department: str
    left_on: date | None
    due_on: date
    overdue_days: int


class DisposalLogOut(BaseModel):
    id: int
    card_id: int
    reason: str
    actor: str | None
    disposed_at: datetime


class DisposalOut(BaseModel):
    retention_years: int
    targets: list[DisposalTargetOut]
    logs: list[DisposalLogOut]


@router.get("/disposal", response_model=DisposalOut)
def disposal(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    logs = list(db.scalars(select(DisposalLog).order_by(DisposalLog.disposed_at.desc()).limit(200)))
    names = user_names(db, {x.actor_id for x in logs})
    return DisposalOut(
        retention_years=sysconf.current().retention_years_after_leave,
        targets=[DisposalTargetOut(**t) for t in disposal_targets(db)],
        logs=[
            DisposalLogOut(id=x.id, card_id=x.card_id, reason=x.reason, actor=names.get(x.actor_id), disposed_at=x.disposed_at)
            for x in logs
        ],
    )


def send_disposal_notice(db: Session) -> int:
    """매월 1일 전체 관리자에게 파기 대상 건수와 링크만 보낸다(이름 없음). 대상이 없으면 보내지 않는다."""
    n = len(disposal_targets(db))
    if n == 0:
        return 0
    admins = [u.email for u in db.scalars(select(User).where(User.status == STATUS_ACTIVE, User.role == "admin"))]
    link = f"{get_settings().public_base_url}/settings/disposal"
    mailer.send_mail(
        admins,
        "파기 대상 카드 알림",
        f"퇴사 후 보관 기간이 지난 인사카드가 {n}건 있습니다.\n"
        f"아래 링크에서 확인하고, 필요하면 카드 화면에서 직접 파기하세요.\n\n{link}\n",
    )
    return n
