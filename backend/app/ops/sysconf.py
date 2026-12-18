"""설정 화면에서 바꾸는 시스템 설정(spec 9장): SMTP, 경고문·하단 문구, 허용 IP, 보관 기간.

값은 system_settings 테이블에 키별로 저장하고, 저장된 값이 없으면 환경 변수(.env) 값을 기본으로 쓴다.
SMTP 비밀번호는 암호화해 저장하고 화면에는 돌려주지 않는다.
여러 요청에서 자주 읽으므로 짧게 캐시하고, 저장하면 바로 캐시를 비운다.
"""
import ipaddress
import json
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.common.crypto import decrypt, encrypt
from app.config import get_settings
from app.db import Base, SessionLocal


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text)  # JSON
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


@dataclass
class SysConf:
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    smtp_starttls: bool
    smtp_ssl: bool
    login_warning: str
    footer_notice: str
    ip_allowlist_enabled: bool
    ip_allowlist: list[str] = field(default_factory=list)
    retention_years_after_leave: int = 3
    audit_retention_years: int = 3

    def ip_allowed(self, ip: str | None) -> bool:
        if not self.ip_allowlist_enabled:
            return True
        return ip_in_list(ip, self.ip_allowlist)


EDITABLE = (
    "smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from", "smtp_starttls", "smtp_ssl",
    "login_warning", "footer_notice", "ip_allowlist_enabled", "ip_allowlist",
    "retention_years_after_leave", "audit_retention_years",
)
SECRET_KEYS = ("smtp_password",)
JOB_PREFIX = "_job_"  # 예약 작업 상태(마지막 백업일 등). 화면에는 보이지 않는다


def parse_networks(items: list[str]) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """'192.168.1.0/24', '10.8.0.5' 같은 값을 네트워크로. 잘못된 값이면 ValueError."""
    nets = []
    for raw in items:
        s = raw.strip()
        if not s:
            continue
        nets.append(ipaddress.ip_network(s, strict=False))
    return nets


def ip_in_list(ip: str | None, items: list[str]) -> bool:
    if not ip:
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped  # type: ignore[assignment]
    try:
        nets = parse_networks(items)
    except ValueError:
        return False
    return any(addr.version == n.version and addr in n for n in nets)


def _defaults() -> dict:
    s = get_settings()
    return {
        "smtp_host": s.smtp_host,
        "smtp_port": s.smtp_port,
        "smtp_user": s.smtp_user,
        "smtp_password": s.smtp_password,
        "smtp_from": s.smtp_from,
        "smtp_starttls": s.smtp_starttls,
        "smtp_ssl": s.smtp_ssl,
        "login_warning": s.login_warning,
        "footer_notice": s.footer_notice,
        "ip_allowlist_enabled": s.ip_allowlist_enabled,
        "ip_allowlist": [x.strip() for x in s.allowed_ips.split(",") if x.strip()],
        "retention_years_after_leave": s.retention_years_after_leave,
        "audit_retention_years": s.audit_retention_years,
    }


_lock = threading.Lock()
_cache: tuple[float, SysConf] | None = None
TTL_SECONDS = 10


def load(db: Session) -> SysConf:
    values = _defaults()
    for row in db.scalars(select(SystemSetting).where(SystemSetting.key.in_(EDITABLE))):
        v = json.loads(row.value)
        if row.key in SECRET_KEYS and v:
            v = decrypt(v)
        values[row.key] = v
    return SysConf(**values)


def current() -> SysConf:
    """캐시된 현재 설정. DB를 못 읽으면 환경 변수 기본값을 쓴다."""
    global _cache
    with _lock:
        if _cache and time.monotonic() - _cache[0] < TTL_SECONDS:
            return _cache[1]
    try:
        with SessionLocal() as db:
            conf = load(db)
    except Exception:
        conf = SysConf(**_defaults())
    with _lock:
        _cache = (time.monotonic(), conf)
    return conf


def invalidate() -> None:
    global _cache
    with _lock:
        _cache = None


def save(db: Session, changes: dict, actor_id: int | None) -> list[str]:
    """바뀐 키 목록을 돌려준다(감사 로그용, 값은 남기지 않는다)."""
    now = load(db)
    changed = []
    for key, value in changes.items():
        if key not in EDITABLE:
            continue
        if key in SECRET_KEYS and value is None:
            continue  # 비밀번호 칸을 비워 두면 기존 값 유지
        if getattr(now, key) == value:
            continue
        stored = encrypt(value) if (key in SECRET_KEYS and value) else value
        row = db.get(SystemSetting, key)
        if row is None:
            db.add(SystemSetting(key=key, value=json.dumps(stored, ensure_ascii=False), updated_by_id=actor_id))
        else:
            row.value = json.dumps(stored, ensure_ascii=False)
            row.updated_by_id = actor_id
        changed.append(key)
    db.commit()
    invalidate()
    return changed


def get_job_state(db: Session, name: str) -> str | None:
    row = db.get(SystemSetting, JOB_PREFIX + name)
    return json.loads(row.value) if row else None


def set_job_state(db: Session, name: str, value: str) -> None:
    row = db.get(SystemSetting, JOB_PREFIX + name)
    if row is None:
        db.add(SystemSetting(key=JOB_PREFIX + name, value=json.dumps(value)))
    else:
        row.value = json.dumps(value)
    db.commit()


def as_public_dict(conf: SysConf) -> dict:
    d = asdict(conf)
    d["smtp_password_set"] = bool(d.pop("smtp_password"))
    return d
