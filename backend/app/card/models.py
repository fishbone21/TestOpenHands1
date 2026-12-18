"""card 앱 모델(spec v0.2): 내부 직원 인사카드, 재직 기간, 부서·보직 이력, 이벤트, 파일, 파기 로그.

- 카드는 재직·퇴사 두 상태만 가진다(spec 2장). 지원자 정보는 저장하지 않는다.
- 전화번호·이메일·메모는 암호화해 저장한다(spec 8장).
- 연월 값은 "YYYY-MM" 문자열로 저장한다.
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

# 상태(spec 2장)
ST_EMPLOYED = "employed"  # 재직
ST_LEFT = "left"  # 퇴사
STATUSES = (ST_EMPLOYED, ST_LEFT)
STATUS_LABEL = {ST_EMPLOYED: "재직", ST_LEFT: "퇴사"}
# 허용 전환: 재직 → 퇴사, 퇴사 → 재직(재입사)
TRANSITIONS: dict[str, tuple[str, ...]] = {ST_EMPLOYED: (ST_LEFT,), ST_LEFT: (ST_EMPLOYED,)}

EXIT_REASONS = {"voluntary": "자발", "recommended": "권고", "contract_end": "계약만료", "other": "기타"}
EMPLOYMENT_TYPES = {"regular": "정규직", "contract": "계약직", "other": "기타"}
GRADES = ("A", "B", "C", "D")

EVENT_USER = "user"
EVENT_SYSTEM = "system"  # 상태 변경 등 자동 기록. 사용자가 수정·삭제할 수 없다

# 파일 분류
FILE_ONBOARDING = "onboarding"  # 입사 서류(이력서·면접평가 등)
FILE_ATTACHMENT = "attachment"  # 근로계약서 등 그 밖의 카드 단위 파일
FILE_CATEGORIES = (FILE_ONBOARDING, FILE_ATTACHMENT)
FILE_EVAL_SELF = "eval_self"  # 자기평가 파일
FILE_EVAL_LEADER = "eval_leader"  # 팀장평가 파일
EVAL_FILE_KINDS = {FILE_EVAL_SELF: "자기평가", FILE_EVAL_LEADER: "팀장평가"}

EVAL_IN_PROGRESS = "in_progress"  # 진행중
EVAL_CONFIRMED = "confirmed"  # 확정
DOC_TYPES = {
    "resume": "이력서",
    "cover_letter": "자기소개서",
    "portfolio": "포트폴리오",
    "interview": "면접평가",
    "other": "기타",
}


class Department(Base):
    """설정 > 부서 목록. 이름을 바꿔도 카드의 부서 이력은 당시 이름 그대로 남는다(문자열로 보관)."""

    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Card(Base):
    __tablename__ = "cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(10), default=ST_EMPLOYED, index=True)

    # 기본 정보
    name: Mapped[str] = mapped_column(String(100), index=True)
    employee_no: Mapped[str | None] = mapped_column(String(30), nullable=True, unique=True)
    email_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(10), nullable=True)
    memo_enc: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 재직 정보(현재 값). 변경 이력은 CardAssignment, 재직 기간은 CardEmployment
    department: Mapped[str] = mapped_column(String(100), index=True)
    position: Mapped[str] = mapped_column(String(100))
    employment_type: Mapped[str] = mapped_column(String(10), default="regular")

    status_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    educations: Mapped[list["CardEducation"]] = relationship(
        cascade="all, delete-orphan", order_by="CardEducation.sort", passive_deletes=True
    )
    careers: Mapped[list["CardCareer"]] = relationship(
        cascade="all, delete-orphan", order_by="CardCareer.sort", passive_deletes=True
    )
    employments: Mapped[list["CardEmployment"]] = relationship(
        cascade="all, delete-orphan", order_by="CardEmployment.hired_on", passive_deletes=True
    )


class CardEducation(Base):
    """입사 전 학력(선택 입력)."""

    __tablename__ = "card_educations"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    school: Mapped[str] = mapped_column(String(100))
    major: Mapped[str | None] = mapped_column(String(100), nullable=True)
    graduated_ym: Mapped[str | None] = mapped_column(String(7), nullable=True)


class CardCareer(Base):
    """입사 전 경력(선택 입력)."""

    __tablename__ = "card_careers"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    company: Mapped[str] = mapped_column(String(200))
    position: Mapped[str | None] = mapped_column(String(100), nullable=True)
    start_ym: Mapped[str | None] = mapped_column(String(7), nullable=True)
    end_ym: Mapped[str | None] = mapped_column(String(7), nullable=True)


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
    """부서·보직 변경 이력(변경일, 변경자, 이후 값. 이전 값은 직전 행)."""

    __tablename__ = "card_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    effective_on: Mapped[date] = mapped_column(Date)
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
    # 시스템 이벤트의 구조화된 정보(예: {"from": "employed", "to": "left"})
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


class CardFile(Base):
    """카드에 딸린 업로드 파일. 내용은 암호화해 웹 루트 밖(UPLOAD_DIR)에 무작위 이름으로 저장한다."""

    __tablename__ = "card_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(20), index=True)
    doc_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # 입사 서류가 속한 재직 기간(재입사 시 이전 이력서는 그 기간의 서류로 남는다)
    employment_id: Mapped[int | None] = mapped_column(
        ForeignKey("card_employments.id", ondelete="SET NULL"), nullable=True
    )
    # 평가 파일이면 그 평가. 교체·삭제한 평가 파일은 superseded_at을 채워 "이전 버전"으로 남긴다
    evaluation_id: Mapped[int | None] = mapped_column(
        ForeignKey("card_evaluations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # 상담 첨부파일이면 그 상담
    counsel_id: Mapped[int | None] = mapped_column(ForeignKey("counsels.id", ondelete="CASCADE"), nullable=True, index=True)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    superseded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(64), unique=True)
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CardEvaluation(Base):
    """연도별 평가(spec 4장). 한 직원·한 연도에 하나. 파일을 먼저 올리고 등급은 나중에 확정할 수 있다."""

    __tablename__ = "card_evaluations"
    __table_args__ = (UniqueConstraint("card_id", "year", name="uq_card_evaluations_card_year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(15), default=EVAL_IN_PROGRESS)
    leader_name: Mapped[str | None] = mapped_column(String(100), nullable=True)  # 팀장평가를 한 팀장
    grade: Mapped[str | None] = mapped_column(String(1), nullable=True)
    comment_enc: Mapped[str | None] = mapped_column(Text, nullable=True)  # 최종 평가 코멘트(암호화)
    confirmed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    confirmed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    revisions: Mapped[list["CardEvaluationRevision"]] = relationship(
        cascade="all, delete-orphan", order_by="CardEvaluationRevision.id.desc()", passive_deletes=True
    )


class CardEvaluationRevision(Base):
    """확정된 등급·코멘트를 고치기 전 값."""

    __tablename__ = "card_evaluation_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    evaluation_id: Mapped[int] = mapped_column(ForeignKey("card_evaluations.id", ondelete="CASCADE"), index=True)
    grade: Mapped[str] = mapped_column(String(1))
    comment_enc: Mapped[str] = mapped_column(Text)
    edited_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    edited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


SALARY_TYPES = {
    "initial": "입사 시 최초 연봉",
    "regular": "정기 인상",
    "promotion": "승진",
    "special": "특별 조정",
    "decrease": "감액",
    "other": "기타",
}
BONUS_TYPES = {"performance": "성과급", "holiday": "명절", "special": "특별", "other": "기타"}


class SalaryChange(Base):
    """연봉 변경 기록(spec 5장). 금액·메모는 암호화해 저장한다. 삭제는 휴지통(deleted_at)."""

    __tablename__ = "salary_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    effective_on: Mapped[date] = mapped_column(Date)
    change_type: Mapped[str] = mapped_column(String(15))
    before_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_enc: Mapped[str] = mapped_column(Text)
    eval_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memo_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    revisions: Mapped[list["SalaryChangeRevision"]] = relationship(
        cascade="all, delete-orphan", order_by="SalaryChangeRevision.id.desc()", passive_deletes=True
    )


class SalaryChangeRevision(Base):
    """연봉 기록을 고치기 전 값."""

    __tablename__ = "salary_change_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    salary_change_id: Mapped[int] = mapped_column(ForeignKey("salary_changes.id", ondelete="CASCADE"), index=True)
    effective_on: Mapped[date] = mapped_column(Date)
    change_type: Mapped[str] = mapped_column(String(15))
    before_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_enc: Mapped[str] = mapped_column(Text)
    eval_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memo_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    edited_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    edited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Bonus(Base):
    """보너스 지급 기록(spec 5장). 금액·메모는 암호화해 저장한다."""

    __tablename__ = "bonuses"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    paid_on: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(15))
    amount_enc: Mapped[str] = mapped_column(Text)
    eval_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memo_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    revisions: Mapped[list["BonusRevision"]] = relationship(
        cascade="all, delete-orphan", order_by="BonusRevision.id.desc()", passive_deletes=True
    )


class BonusRevision(Base):
    __tablename__ = "bonus_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    bonus_id: Mapped[int] = mapped_column(ForeignKey("bonuses.id", ondelete="CASCADE"), index=True)
    paid_on: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(15))
    amount_enc: Mapped[str] = mapped_column(Text)
    eval_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memo_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    edited_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    edited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RaiseGuideline(Base):
    """설정 > 등급별 권장 인상률(평가 연도별). 참고 표시에만 쓰고 금액을 자동으로 채우지 않는다."""

    __tablename__ = "raise_guidelines"
    __table_args__ = (UniqueConstraint("year", "grade", name="uq_raise_guidelines_year_grade"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    grade: Mapped[str] = mapped_column(String(1))
    rate: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RaiseGuidelineRevision(Base):
    """권장 인상률 변경 이력(이전 값·이후 값·수정자·일시)."""

    __tablename__ = "raise_guideline_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    grade: Mapped[str] = mapped_column(String(1))
    old_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    new_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    edited_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    edited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


COUNSEL_YEAR_END = "year_end"  # 연말 상담
COUNSEL_SPECIAL = "special"  # 특별 상담
SPECIAL_TYPES = {
    "grievance": "고충",
    "performance": "성과",
    "compensation": "보상",
    "transfer": "이동",
    "resignation": "퇴사 의사",
    "discipline": "징계",
    "personal": "개인 사정",
    "other": "기타",
}
FILE_COUNSEL = "counsel"  # 상담 첨부파일


class Counsel(Base):
    """연말·특별 상담(spec 6장). 제목·내용·의견·후속 조치는 암호화해 저장한다. 삭제는 휴지통."""

    __tablename__ = "counsels"
    __table_args__ = (
        # 연말 상담은 한 직원·한 연도에 하나(휴지통에 있는 것은 제외)
        Index(
            "uq_counsels_year_end",
            "card_id",
            "year",
            unique=True,
            postgresql_where=text("kind = 'year_end' AND deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    year: Mapped[int] = mapped_column(Integer)  # 연말 상담은 상담 연도, 특별 상담은 상담일의 연도
    held_on: Mapped[date] = mapped_column(Date)
    special_type: Mapped[str | None] = mapped_column(String(15), nullable=True)
    title_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    counselors: Mapped[str] = mapped_column(String(300))
    content_enc: Mapped[str] = mapped_column(Text)
    opinion_enc: Mapped[str | None] = mapped_column(Text, nullable=True)  # 직원 의견·요청 사항(연말)
    follow_up_enc: Mapped[str | None] = mapped_column(Text, nullable=True)  # 합의·후속 조치
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    revisions: Mapped[list["CounselRevision"]] = relationship(
        cascade="all, delete-orphan", order_by="CounselRevision.id.desc()", passive_deletes=True
    )


class CounselRevision(Base):
    """상담 기록을 고치기 전 내용."""

    __tablename__ = "counsel_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    counsel_id: Mapped[int] = mapped_column(ForeignKey("counsels.id", ondelete="CASCADE"), index=True)
    held_on: Mapped[date] = mapped_column(Date)
    year: Mapped[int] = mapped_column(Integer)
    special_type: Mapped[str | None] = mapped_column(String(15), nullable=True)
    title_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    counselors: Mapped[str] = mapped_column(String(300))
    content_enc: Mapped[str] = mapped_column(Text)
    opinion_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    follow_up_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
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
