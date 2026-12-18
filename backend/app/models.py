"""Alembic이 전체 메타데이터를 찾을 수 있도록 모든 모델을 모아 import한다."""
from app.admin.models import LoginSession, OneTimeToken, User  # noqa: F401
from app.card import models as card_models  # noqa: F401
from app.card import compensation, counsels, evaluations, history  # noqa: F401  (확장점 등록)
from app.db import Base  # noqa: F401
from app.ops import audit, sysconf  # noqa: F401,E402  (감사 로그·시스템 설정 테이블)
