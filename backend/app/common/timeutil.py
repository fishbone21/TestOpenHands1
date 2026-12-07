from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def today() -> date:
    """회사 기준(한국 시간) 오늘 날짜. 테스트에서는 이 함수를 바꿔 날짜를 고정한다."""
    return datetime.now(KST).date()
