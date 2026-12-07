"""card 앱 입출력 형식.

입력 모델에 없는 필드(사진, 생년월일, 주민등록번호, 가족 사항 등 수집 금지 항목)는
pydantic이 무시하므로 저장되지 않는다(spec 3장).
"""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, model_validator

from app.card.models import EXIT_REASONS, GRADES, STATUSES

YM = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def _blank_to_none(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


Text100 = Annotated[str | None, Field(max_length=100), AfterValidator(_blank_to_none)]
Text200 = Annotated[str | None, Field(max_length=200), AfterValidator(_blank_to_none)]
LongText = Annotated[str | None, Field(max_length=5000), AfterValidator(_blank_to_none)]


def _strip(v):
    return v.strip() if isinstance(v, str) else v


# 앞뒤 공백을 지운 뒤 길이를 검사한다(공백만 입력하면 거부)
Required100 = Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=100)]
Required200 = Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=200)]


def _check_email(v: str | None) -> str | None:
    from app.common.security import is_valid_email

    v = _blank_to_none(v)
    if v is None:
        return None
    v = v.lower()
    if not is_valid_email(v):
        raise ValueError("이메일 형식이 올바르지 않습니다.")
    return v


def _check_phone(v: str | None) -> str | None:
    v = _blank_to_none(v)
    if v is None:
        return None
    import re

    if not re.fullmatch(r"[0-9+\-() ]{7,20}", v):
        raise ValueError("전화번호 형식이 올바르지 않습니다.")
    return v


def _check_url(v: str | None) -> str | None:
    v = _blank_to_none(v)
    if v is None:
        return None
    # javascript: 등 다른 스킴은 링크로 쓰이면 위험하므로 http(s)만 허용
    if not (v.startswith("https://") or v.startswith("http://")):
        raise ValueError("링크는 http:// 또는 https:// 로 시작해야 합니다.")
    return v


class EducationIn(BaseModel):
    school: Required100
    major: Text100 = None
    gpa: Annotated[str | None, Field(max_length=10), AfterValidator(_blank_to_none)] = None
    gpa_max: Annotated[str | None, Field(max_length=10), AfterValidator(_blank_to_none)] = None
    start_ym: YM | None = None
    graduated_ym: YM | None = None


class ActivityIn(BaseModel):
    kind: Literal["activity", "training"]
    name: Required200
    start_ym: YM | None = None
    end_ym: YM | None = None
    description: LongText = None


class CareerIn(BaseModel):
    company: Required200
    position: Text100 = None
    start_ym: YM | None = None
    end_ym: YM | None = None
    is_current: bool = False
    is_parttime: bool = False
    duties: LongText = None

    @model_validator(mode="after")
    def _current(self):
        if self.is_current:
            self.end_ym = None
        return self


class ProjectIn(BaseModel):
    name: Required200
    summary: LongText = None


class CardIn(BaseModel):
    name: Required100
    email: Annotated[str | None, Field(max_length=254), AfterValidator(_check_email)] = None
    phone: Annotated[str | None, Field(max_length=30), AfterValidator(_check_phone)] = None
    apply_channel: Text100 = None
    applied_on: date | None = None
    folder_id: int | None = None
    gender: Literal["남", "여"] | None = None
    github_url: Annotated[str | None, Field(max_length=300), AfterValidator(_check_url)] = None
    gap_override: LongText = None
    educations: list[EducationIn] = Field(default_factory=list, max_length=20)
    activities: list[ActivityIn] = Field(default_factory=list, max_length=50)
    careers: list[CareerIn] = Field(default_factory=list, max_length=50)
    projects: list[ProjectIn] = Field(default_factory=list, max_length=50)


class StatusChangeIn(BaseModel):
    to: Literal[STATUSES]  # type: ignore[valid-type]
    # 재직 전환(입사·재입사)
    hired_on: date | None = None
    department: Text100 = None
    position: Text100 = None
    # 퇴사 전환
    left_on: date | None = None
    exit_reason: Literal[tuple(EXIT_REASONS)] | None = None  # type: ignore[valid-type]
    exit_memo: LongText = None
    # 보류 전환
    hold_reason: LongText = None
    hold_review_on: date | None = None
    # 공통 메모(타임라인에 함께 기록)
    memo: LongText = None


class AssignmentIn(BaseModel):
    department: Required100
    position: Required100


class MoveIn(BaseModel):
    folder_id: int | None = None


class DeleteIn(BaseModel):
    confirm_name: str = Field(max_length=100)
    reason: Literal["manual", "applicant_request"] = "manual"


class FolderIn(BaseModel):
    name: Required100
    parent_id: int | None = None


class FolderRenameIn(BaseModel):
    name: Required100


class EventIn(BaseModel):
    occurred_on: date
    title: Required200
    content: LongText = None


class EvaluationIn(BaseModel):
    grade: Literal[GRADES]  # type: ignore[valid-type]
    comment: Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=5000)]


# ---------- 출력 ----------


class FolderOut(BaseModel):
    id: int
    name: str
    parent_id: int | None
    card_count: int


class FolderTreeOut(BaseModel):
    folders: list[FolderOut]
    total: int
    unfiled: int


class CardListItem(BaseModel):
    id: int
    name: str
    status: str
    folder_id: int | None
    folder: str | None
    school: str | None
    recent_company: str | None
    date: date | None
    date_kind: Literal["applied", "hired"]


class CardListOut(BaseModel):
    items: list[CardListItem]
    total: int
    page: int
    page_size: int


class GapOut(BaseModel):
    start_ym: str
    end_ym: str
    months: int


class GapResultOut(BaseModel):
    gaps: list[GapOut]
    unclear: list[str]
    reference_ym: str
    override: str | None


class EmploymentOut(BaseModel):
    id: int
    hired_on: date
    left_on: date | None
    exit_reason: str | None
    exit_memo: str | None


class AssignmentOut(BaseModel):
    department: str
    position: str
    changed_by: str | None
    changed_at: datetime


class CardOut(BaseModel):
    id: int
    status: str
    allowed_transitions: list[str]
    folder_id: int | None
    folder: str | None
    name: str
    email: str | None
    phone: str | None
    apply_channel: str | None
    applied_on: date | None
    gender: str | None
    github_url: str | None
    gap_override: str | None
    hold_reason: str | None
    hold_review_on: date | None
    department: str | None
    position: str | None
    educations: list[EducationIn]
    activities: list[ActivityIn]
    careers: list[CareerIn]
    projects: list[ProjectIn]
    gap: GapResultOut
    employments: list[EmploymentOut]
    assignments: list[AssignmentOut]
    created_at: datetime
    updated_at: datetime
    status_changed_at: datetime


class EventRevisionOut(BaseModel):
    occurred_on: date
    title: str
    content: str | None
    edited_by: str | None
    edited_at: datetime


class EventOut(BaseModel):
    id: int
    card_id: int
    kind: str
    occurred_on: date
    title: str
    content: str | None
    data: dict | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime | None
    deleted_at: datetime | None
    deleted_by: str | None
    revisions: list[EventRevisionOut]


class TrashEventOut(EventOut):
    card_name: str


class EvaluationRevisionOut(BaseModel):
    grade: str
    comment: str
    edited_by: str | None
    edited_at: datetime


class EvaluationOut(BaseModel):
    year: int
    grade: str
    comment: str
    updated_by: str | None
    updated_at: datetime
    revisions: list[EvaluationRevisionOut]


class EvaluationsOut(BaseModel):
    editable: bool
    years: list[int]  # 입력 가능한 연도(입사 연도 ~ 현재 연도), 최신순
    items: list[EvaluationOut]
