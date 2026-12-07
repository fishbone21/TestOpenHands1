"""공통 이메일 발송 모듈."""
import logging
import smtplib
from email.message import EmailMessage

from app.config import get_settings

log = logging.getLogger("insacard.mail")

# 테스트에서 발송 내용을 확인하기 위한 훅. None이 아니면 SMTP 대신 이 리스트에 쌓는다.
outbox: list[EmailMessage] | None = None


def send_mail(to: list[str] | str, subject: str, body: str) -> bool:
    """발송 성공 여부를 돌려준다. 실패는 로그로 남기고 호출자가 화면에 알린다."""
    s = get_settings()
    recipients = [to] if isinstance(to, str) else list(to)
    if not recipients:
        return True
    msg = EmailMessage()
    msg["From"] = s.smtp_from
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = f"[인사카드] {subject}"
    msg.set_content(body)

    if outbox is not None:
        outbox.append(msg)
        return True
    try:
        smtp_cls = smtplib.SMTP_SSL if s.smtp_ssl else smtplib.SMTP
        with smtp_cls(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_starttls and not s.smtp_ssl:
                smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
        return True
    except Exception:
        log.exception("메일 발송 실패: to=%s subject=%s", recipients, subject)
        return False
