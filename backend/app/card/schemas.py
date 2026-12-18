"""card 앱 입출력 형식.

입력 모델에 없는 필드(사진, 생년월일, 주민등록번호, 가족 사항 등 수집 금지 항목)는
pydantic이 무시하므로 저장되지 않는다(spec 3장).
"""
import re
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field

from app.card.models import EMPLOYMENT_TYPES, EXIT_REASONS, STATUSES

YM = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def _blank_to_none(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


def _strip(v):
    return v.strip() if isinstance(v, str) else v


Text30 = Annotated[str | None, Field(max_length=30), AfterValidator(_blank_to_none)]
Text100 = Annotated[str | None, Field(max_length=100), AfterValidator(_blank_to_none)]
LongText = Annotated[str | None, Field(max_length=5000), AfterValidator(_blank_to_none)]
# 앞뒤 공백을 지운 뒤 길이를 검사한다(공백만 입력하면 거부)
Required100 = Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=100)]
Required200 = Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=200)]
# 길이 제한 없는 긴 텍스트(상담 내용 등). 비정상적으로 큰 요청만 막는다
UnlimitedText = Annotated[str | None, Field(max_length=200_000), AfterValidator(_blank_to_none)]
RequiredUnlimited = Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=200_000)]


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
    if not re.fullmatch(r"[0-9+\-() ]{7,20}", v):
        raise ValueError("전화번호 형식이 올바르지 않습니다.")
    return v


class EducationIn(BaseModel):
    school: Required100
    major: Text100 = None
    graduated_ym: YM | None = None


class CareerIn(BaseModel):
    company: Required200
    position: Text100 = None
    start_ym: YM | None = None
    end_ym: YM | None = None


class CardBaseIn(BaseModel):
    """등록·수정 공통 항목."""

    name: Required100
    employee_no: Text30 = None
    email: Annotated[str | None, Field(max_length=254), AfterValidator(_check_email)] = None
    phone: Annotated[str | None, Field(max_length=30), AfterValidator(_check_phone)] = None
    gender: Literal["남", "여"] | None = None
    employment_type: Literal[tuple(EMPLOYMENT_TYPES)] = "regular"  # type: ignore[valid-type]
    memo: LongText = None
    educations: list[EducationIn] = Field(default_factory=list, max_length=20)
    careers: list[CareerIn] = Field(default_factory=list, max_length=50)


class CardCreateIn(CardBaseIn):
    """직원 등록. 카드는 항상 재직으로 만들며 입사일·부서·보직이 필수다(spec 2장)."""

    hired_on: date
    department: Required100
    position: Required100


class CardUpdateIn(CardBaseIn):
    """기본 정보 수정. 부서·보직은 /assignment, 상태는 /status로 바꾼다."""


class StatusChangeIn(BaseModel):
    to: Literal[STATUSES]  # type: ignore[valid-type]
    # 재입사
    hired_on: date | None = None
    department: Text100 = None
    position: Text100 = None
    # 퇴사
    left_on: date | None = None
    exit_reason: Literal[tuple(EXIT_REASONS)] | None = None  # type: ignore[valid-type]
    exit_memo: LongText = None
    # 공통 메모(타임라인에 함께 기록)
    memo: LongText = None


class AssignmentIn(BaseModel):
    department: Required100
    position: Required100
    effective_on: date | None = None  # 비우면 오늘


class DeleteIn(BaseModel):
    confirm_name: str = Field(max_length=100)


class DepartmentIn(BaseModel):
    name: Required100
    active: bool = True


class DepartmentOrderIn(BaseModel):
    ids: list[int] = Field(max_length=500)


class EventIn(BaseModel):
    occurred_on: date
    title: Required200
    content: LongText = None


# ---------- 출력 ----------


class DepartmentOut(BaseModel):
    id: int
    name: str
    active: bool
    sort: int
    card_count: int


class CardListItem(BaseModel):
    id: int
    name: str
    employee_no: str | None
    status: str
    department: str
    position: str
    hired_on: date | None
    latest_grade: str | None = None
    latest_grade_year: int | None = None
    salary: int | None = None  # 연봉 표시를 켰을 때만 채운다(C단계)


class CardListOut(BaseModel):
    items: list[CardListItem]
    total: int
    page: int
    page_size: int


class EmploymentOut(BaseModel):
    id: int
    hired_on: date
    left_on: date | None
    exit_reason: str | None
    exit_memo: str | None


class AssignmentOut(BaseModel):
    effective_on: date
    department: str
    position: str
    changed_by: str | None
    changed_at: datetime


class FileOut(BaseModel):
    id: int
    category: str
    doc_type: str | None
    employment_id: int | None
    original_name: str
    content_type: str
    size: int
    previewable: bool
    uploaded_by: str | None
    uploaded_at: datetime


class CardOut(BaseModel):
    id: int
    status: str
    allowed_transitions: list[str]
    name: str
    employee_no: str | None
    email: str | None
    phone: str | None
    gender: str | None
    employment_type: str
    memo: str | None
    department: str
    position: str
    educations: list[EducationIn]
    careers: list[CareerIn]
    employments: list[EmploymentOut]
    assignments: list[AssignmentOut]
    deletable: bool
    delete_blocked_reason: str | None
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
