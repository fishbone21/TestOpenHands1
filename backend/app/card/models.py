"""card 앱 모델: 폴더, 인사카드(학력·기타 이력·경력·프로젝트), 재직 이력, 이벤트, 평가, 파기 로그.

- 전화번호·이메일은 암호화해 저장한다(spec 8장). 3단계 중복 확인을 위해 정규화한 값의 HMAC 인덱스도 둔다.
- 연월 값은 "YYYY-MM" 문자열로 저장한다(이력서의 연월 단위 정보에 맞춤).
"""
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

# 상태(spec 2장)
ST_APPLYING = "applying"  # 지원중
ST_ON_HOLD = "on_hold"  # 보류
ST_REJECTED = "rejected"  # 불합격
ST_EMPLOYED = "employed"  # 재직
ST_LEFT = "left"  # 퇴사
STATUSES = (ST_APPLYING, ST_ON_HOLD, ST_REJECTED, ST_EMPLOYED, ST_LEFT)
STATUS_LABEL = {
    ST_APPLYING: "지원중",
    ST_ON_HOLD: "보류",
    ST_REJECTED: "불합격",
    ST_EMPLOYED: "재직",
    ST_LEFT: "퇴사",
}
# 허용 전환(spec 2장). 그 밖의 전환은 거부한다
TRANSITIONS: dict[str, tuple[str, ...]] = {
    ST_APPLYING: (ST_ON_HOLD, ST_REJECTED, ST_EMPLOYED),
    ST_ON_HOLD: (ST_APPLYING, ST_REJECTED),
    ST_REJECTED: (ST_APPLYING,),
    ST_EMPLOYED: (ST_LEFT,),
    ST_LEFT: (ST_EMPLOYED,),
}

EXIT_REASONS = {"voluntary": "자발", "recommended": "권고", "contract_end": "계약만료", "other": "기타"}
GRADES = ("A", "B", "C", "D")

EVENT_USER = "user"
EVENT_SYSTEM = "system"  # 상태 변경 등 자동 기록. 사용자가 수정·삭제할 수 없다


class Folder(Base):
    """지원 포지션 폴더. 2단계까지 중첩(parent_id가 있는 폴더는 하위 폴더를 가질 수 없다)."""

    __tablename__ = "folders"
    __table_args__ = (UniqueConstraint("parent_id", "name", name="uq_folders_parent_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id", ondelete="RESTRICT"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Card(Base):
    __tablename__ = "cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(10), default=ST_APPLYING, index=True)
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id", ondelete="RESTRICT"), nullable=True, index=True)

    # 기본 정보
    name: Mapped[str] = mapped_column(String(100), index=True)
    email_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_index: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    phone_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone_index: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    apply_channel: Mapped[str | None] = mapped_column(String(100), nullable=True)
    applied_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(10), nullable=True)
    github_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # 공백 기간: 자동 계산은 참고용이고, 관리자가 적은 내용이 있으면 그것을 우선 표시한다
    gap_override: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 보류 정보(보류 지정 시 필수)
    hold_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    hold_review_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    # 재직 정보(현재 값). 변경 이력은 CardAssignment, 재직 기간은 CardEmployment
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)
    position: Mapped[str | None] = mapped_column(String(100), nullable=True)

    status_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    folder: Mapped[Folder | None] = relationship()
    educations: Mapped[list["CardEducation"]] = relationship(
        cascade="all, delete-orphan", order_by="CardEducation.sort", passive_deletes=True
    )
    activities: Mapped[list["CardActivity"]] = relationship(
        cascade="all, delete-orphan", order_by="CardActivity.sort", passive_deletes=True
    )
    careers: Mapped[list["CardCareer"]] = relationship(
        cascade="all, delete-orphan", order_by="CardCareer.sort", passive_deletes=True
    )
    projects: Mapped[list["CardProject"]] = relationship(
        cascade="all, delete-orphan", order_by="CardProject.sort", passive_deletes=True
    )
    employments: Mapped[list["CardEmployment"]] = relationship(
        cascade="all, delete-orphan", order_by="CardEmployment.hired_on", passive_deletes=True
    )


class CardEducation(Base):
    __tablename__ = "card_educations"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    school: Mapped[str] = mapped_column(String(100))
    major: Mapped[str | None] = mapped_column(String(100), nullable=True)
    gpa: Mapped[str | None] = mapped_column(String(10), nullable=True)
    gpa_max: Mapped[str | None] = mapped_column(String(10), nullable=True)
    start_ym: Mapped[str | None] = mapped_column(String(7), nullable=True)
    graduated_ym: Mapped[str | None] = mapped_column(String(7), nullable=True)


class CardActivity(Base):
    """기타 이력: 특별활동(activity) 또는 교육기관 이수(training)."""

    __tablename__ = "card_activities"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(200))
    start_ym: Mapped[str | None] = mapped_column(String(7), nullable=True)
    end_ym: Mapped[str | None] = mapped_column(String(7), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class CardCareer(Base):
    __tablename__ = "card_careers"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    company: Mapped[str] = mapped_column(String(200))
    position: Mapped[str | None] = mapped_column(String(100), nullable=True)
    start_ym: Mapped[str | None] = mapped_column(String(7), nullable=True)
    end_ym: Mapped[str | None] = mapped_column(String(7), nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)
    # 아르바이트는 3개월 이상일 때만 공백 계산에서 소속 기간으로 본다
    is_parttime: Mapped[bool] = mapped_column(Boolean, default=False)
    duties: Mapped[str | None] = mapped_column(Text, nullable=True)


class CardProject(Base):
    __tablename__ = "card_projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class CardEmployment(Base):
    """재직 기간 한 번. 재입사하면 새 행이 생기고 이전 기간은 이력으로 남는다."""

    __tablename__ = "card_employments"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    hired_on: Mapped[date] = mapped_column(Date)
    left_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)
    exit_memo: Mapped[str | None] = mapped_column(Text, nullable=True)


class CardAssignment(Base):
    """부서·보직 변경 이력(spec 3장 '변경 시 이력으로 남김')."""

    __tablename__ = "card_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    department: Mapped[str] = mapped_column(String(100))
    position: Mapped[str] = mapped_column(String(100))
    changed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CardEvent(Base):
    """이벤트 타임라인. 삭제는 deleted_at을 채우는 소프트 삭제(휴지통)이며 복구할 수 있다."""

    __tablename__ = "card_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10), default=EVENT_USER)
    occurred_on: Mapped[date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 시스템 이벤트의 구조화된 정보(예: {"from": "applying", "to": "employed"})
    data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    revisions: Mapped[list["CardEventRevision"]] = relationship(
        cascade="all, delete-orphan", order_by="CardEventRevision.id.desc()", passive_deletes=True
    )


class CardEventRevision(Base):
    """이벤트 수정 전 내용."""

    __tablename__ = "card_event_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("card_events.id", ondelete="CASCADE"), index=True)
    occurred_on: Mapped[date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    edited_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    edited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CardEvaluation(Base):
    """연도별 평가(재직자). 한 연도에 하나."""

    __tablename__ = "card_evaluations"
    __table_args__ = (UniqueConstraint("card_id", "year", name="uq_card_evaluations_card_year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    grade: Mapped[str] = mapped_column(String(1))
    comment: Mapped[str] = mapped_column(Text)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    revisions: Mapped[list["CardEvaluationRevision"]] = relationship(
        cascade="all, delete-orphan", order_by="CardEvaluationRevision.id.desc()", passive_deletes=True
    )


class CardEvaluationRevision(Base):
    __tablename__ = "card_evaluation_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    evaluation_id: Mapped[int] = mapped_column(ForeignKey("card_evaluations.id", ondelete="CASCADE"), index=True)
    grade: Mapped[str] = mapped_column(String(1))
    comment: Mapped[str] = mapped_column(Text)
    edited_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    edited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DisposalLog(Base):
    """파기 로그. 카드 ID, 일시, 사유, 실행자만 남기고 이름 등 개인정보는 남기지 않는다(spec 2장)."""

    __tablename__ = "disposal_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(Integer, index=True)  # 카드가 지워지므로 FK 없이 값만 보관
    reason: Mapped[str] = mapped_column(String(200))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    disposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
