"""공통 이메일 발송 모듈. SMTP 값은 설정 화면 값(없으면 .env)을 쓴다."""
import logging
import smtplib
from email.message import EmailMessage

from app.ops import sysconf

log = logging.getLogger("insacard.mail")

# 테스트에서 발송 내용을 확인하기 위한 훅. None이 아니면 SMTP 대신 이 리스트에 쌓는다.
outbox: list[EmailMessage] | None = None


class MailError(Exception):
    pass


def _deliver(conf: sysconf.SysConf, msg: EmailMessage) -> None:
    smtp_cls = smtplib.SMTP_SSL if conf.smtp_ssl else smtplib.SMTP
    with smtp_cls(conf.smtp_host, conf.smtp_port, timeout=15) as smtp:
        if conf.smtp_starttls and not conf.smtp_ssl:
            smtp.starttls()
        if conf.smtp_user:
            smtp.login(conf.smtp_user, conf.smtp_password)
        smtp.send_message(msg)


def send_mail(to: list[str] | str, subject: str, body: str, raise_errors: bool = False) -> bool:
    """발송 성공 여부를 돌려준다. 실패는 로그로 남기고 호출자가 화면에 알린다.
    메일 본문에는 이름·금액·평가·상담 내용을 넣지 않는다(spec 8장)."""
    conf = sysconf.current()
    recipients = [to] if isinstance(to, str) else list(to)
    if not recipients:
        return True
    msg = EmailMessage()
    msg["From"] = conf.smtp_from
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = f"[인사카드] {subject}"
    msg.set_content(body)

    if outbox is not None:
        outbox.append(msg)
        return True
    try:
        _deliver(conf, msg)
        return True
    except Exception as e:
        log.exception("메일 발송 실패: to=%s subject=%s", recipients, subject)
        if raise_errors:
            raise MailError(f"{type(e).__name__}: {e}") from e
        return False
