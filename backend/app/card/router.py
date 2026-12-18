"""인사카드 API(spec v0.2): 부서 목록, 직원 카드, 상태 전환, 부서·보직 변경, 파일, 이벤트 타임라인·휴지통, 수동 삭제.

모든 API는 관리자 전용이다(일반 사용자 역할 없음).
"""
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.admin.models import User
from app.auth.sessions import require_admin
from app.card import schemas as S
from app.card.models import (
    DOC_TYPES,
    EVENT_SYSTEM,
    EVENT_USER,
    EXIT_REASONS,
    FILE_ATTACHMENT,
    FILE_CATEGORIES,
    FILE_COUNSEL,
    FILE_ONBOARDING,
    ST_EMPLOYED,
    ST_LEFT,
    STATUS_LABEL,
    STATUSES,
    TRANSITIONS,
    Card,
    CardAssignment,
    CardCareer,
    CardEducation,
    CardEmployment,
    CardEvent,
    CardEventRevision,
    CardFile,
    Department,
    DisposalLog,
)
from app.card.service import add_system_event, delete_blocked_reason, status_change_title
from app.common import files as filestore
from app.common import timeutil
from app.common.crypto import decrypt, encrypt
from app.config import get_settings
from app.db import get_db

router = APIRouter(prefix="/api", tags=["card"])

PAGE_SIZE = 50  # spec 7장: 한 페이지 50건


def _404(what: str = "인사카드") -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what}을(를) 찾을 수 없습니다.")


def _400(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, msg)


def user_names(db: Session, ids: set[int | None]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u.name for u in db.scalars(select(User).where(User.id.in_(ids)))}


def get_card(db: Session, card_id: int) -> Card:
    card = db.get(Card, card_id)
    if card is None:
        raise _404()
    return card


def _dec(v: str | None) -> str | None:
    return decrypt(v) if v else None


def _enc(v: str | None) -> str | None:
    return encrypt(v) if v else None


# ======================= 부서 목록 =======================


def _dept_out(db: Session, d: Department) -> S.DepartmentOut:
    count = db.scalar(select(func.count()).select_from(Card).where(Card.department == d.name)) or 0
    return S.DepartmentOut(id=d.id, name=d.name, active=d.active, sort=d.sort, card_count=count)


@router.get("/departments", response_model=list[S.DepartmentOut])
def list_departments(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    counts = dict(db.execute(select(Card.department, func.count()).group_by(Card.department)).all())
    return [
        S.DepartmentOut(id=d.id, name=d.name, active=d.active, sort=d.sort, card_count=counts.get(d.name, 0))
        for d in db.scalars(select(Department).order_by(Department.sort, Department.name))
    ]


def _ensure_unique_dept(db: Session, name: str, exclude: int | None = None) -> None:
    q = select(Department).where(Department.name == name)
    if exclude:
        q = q.where(Department.id != exclude)
    if db.scalar(q) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "같은 이름의 부서가 있습니다.")


@router.post("/departments", response_model=S.DepartmentOut, status_code=201)
def create_department(body: S.DepartmentIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    _ensure_unique_dept(db, body.name)
    sort = (db.scalar(select(func.max(Department.sort))) or 0) + 1
    d = Department(name=body.name, active=body.active, sort=sort)
    db.add(d)
    db.commit()
    return _dept_out(db, d)


@router.patch("/departments/{dept_id}", response_model=S.DepartmentOut)
def update_department(dept_id: int, body: S.DepartmentIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """부서명 변경. 현재 그 부서인 카드의 현재 부서명도 바꾸고, 지난 이력은 당시 이름 그대로 둔다(spec 7장)."""
    d = db.get(Department, dept_id)
    if d is None:
        raise _404("부서")
    _ensure_unique_dept(db, body.name, exclude=d.id)
    if d.name != body.name:
        for card in db.scalars(select(Card).where(Card.department == d.name)):
            card.department = body.name
        d.name = body.name
    d.active = body.active
    db.commit()
    return _dept_out(db, d)


@router.post("/departments/order", response_model=list[S.DepartmentOut])
def reorder_departments(body: S.DepartmentOrderIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    by_id = {d.id: d for d in db.scalars(select(Department))}
    for i, did in enumerate(body.ids):
        if did in by_id:
            by_id[did].sort = i
    db.commit()
    return list_departments(db, admin)


@router.delete("/departments/{dept_id}", status_code=204)
def delete_department(dept_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    d = db.get(Department, dept_id)
    if d is None:
        raise _404("부서")
    if db.scalar(select(func.count()).select_from(Card).where(Card.department == d.name)):
        raise _400("직원이 있는 부서는 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.")
    db.delete(d)
    db.commit()


def _check_department(db: Session, name: str, current: str | None = None) -> None:
    """부서는 설정의 부서 목록에서 고른다. 사용 안 함 부서는 새로 배정할 수 없다(현재 값 유지는 허용)."""
    if name == current:
        return
    d = db.scalar(select(Department).where(Department.name == name))
    if d is None or not d.active:
        raise _400("부서는 설정 > 부서 목록에 있는 사용 중인 부서에서 골라야 합니다.")


# ======================= 카드 목록·검색 =======================

SortKey = Literal["name", "employee_no", "status", "department", "position", "hired_on", "latest_grade", "salary"]

# 목록 열 확장점: 이후 단계(평가·연봉)가 서브쿼리를 등록한다
list_extras: dict[str, object] = {}


def _hired_col():
    return (
        select(func.max(CardEmployment.hired_on)).where(CardEmployment.card_id == Card.id).correlate(Card).scalar_subquery()
    )


def _like(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _search_filter(q: str):
    """spec 7장: 이름, 사번, 부서로 검색."""
    pat = _like(q)
    return or_(
        Card.name.ilike(pat, escape="\\"),
        Card.employee_no.ilike(pat, escape="\\"),
        Card.department.ilike(pat, escape="\\"),
    )


@router.get("/cards", response_model=S.CardListOut)
def list_cards(
    q: str = Query("", max_length=100),
    status_: Literal[STATUSES] | None = Query(None, alias="status"),  # type: ignore[valid-type]
    department: str | None = Query(None, max_length=100),
    sort: SortKey = "name",
    order: Literal["asc", "desc"] = "asc",
    page: int = Query(1, ge=1),
    show_salary: bool = False,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
):
    hired = _hired_col()
    grade_fn = list_extras.get("grade")
    grade_col = grade_fn() if grade_fn else None  # type: ignore[operator]
    cols = [Card, hired.label("hired_on")]
    if grade_col is not None:
        cols += [grade_col[0].label("grade"), grade_col[1].label("grade_year")]
    stmt: Select = select(*cols)
    conds = []
    if q.strip():
        conds.append(_search_filter(q.strip()))
    if status_:
        conds.append(Card.status == status_)
    if department:
        conds.append(Card.department == department)
    if conds:
        stmt = stmt.where(and_(*conds))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "name": Card.name,
        "employee_no": Card.employee_no,
        "status": case({s: i for i, s in enumerate(STATUSES)}, value=Card.status),
        "department": Card.department,
        "position": Card.position,
        "hired_on": hired,
    }
    if grade_col is not None:
        sort_map["latest_grade"] = grade_col[0]
    sort_col = sort_map.get(sort, Card.name)
    primary = sort_col.asc().nulls_last() if order == "asc" else sort_col.desc().nulls_last()
    stmt = stmt.order_by(primary, Card.name.asc(), Card.id.desc())
    salary_map = list_extras.get("salary_map")
    if sort == "salary" and show_salary and salary_map is not None:
        # 연봉은 암호화되어 DB에서 정렬할 수 없다. 100명 규모라 전체를 복호화해 정렬한 뒤 자른다
        rows = db.execute(stmt).all()
        sal = salary_map(db, [r[0].id for r in rows])  # type: ignore[operator]
        known = [r for r in rows if sal.get(r[0].id) is not None]
        unknown = [r for r in rows if sal.get(r[0].id) is None]
        known.sort(key=lambda r: sal[r[0].id], reverse=(order == "desc"))
        page_rows = (known + unknown)[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
    else:
        page_rows = db.execute(stmt.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).all()

    items = []
    for row in page_rows:
        card = row[0]
        items.append(
            S.CardListItem(
                id=card.id,
                name=card.name,
                employee_no=card.employee_no,
                status=card.status,
                department=card.department,
                position=card.position,
                hired_on=row[1],
                latest_grade=row[2] if grade_col is not None else None,
                latest_grade_year=row[3] if grade_col is not None else None,
            )
        )
    salary_fill = list_extras.get("salary_fill")
    if show_salary and salary_fill is not None:
        salary_fill(db, actor, items)  # type: ignore[operator]
    return S.CardListOut(items=items, total=total, page=page, page_size=PAGE_SIZE)


# ======================= 카드 생성·조회·수정 =======================


def _apply_base_fields(db: Session, card: Card, body: S.CardBaseIn) -> None:
    if body.employee_no:
        q = select(Card.id).where(Card.employee_no == body.employee_no)
        if card.id:
            q = q.where(Card.id != card.id)
        if db.scalar(q) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "같은 사번의 직원이 이미 있습니다.")
    card.name = body.name
    card.employee_no = body.employee_no
    card.email_enc = _enc(body.email)
    card.phone_enc = _enc(body.phone)
    card.gender = body.gender
    card.employment_type = body.employment_type
    card.memo_enc = _enc(body.memo)
    card.educations = [CardEducation(sort=i, **e.model_dump()) for i, e in enumerate(body.educations)]
    card.careers = [CardCareer(sort=i, **c.model_dump()) for i, c in enumerate(body.careers)]


def card_out(db: Session, card: Card) -> S.CardOut:
    assignments = db.scalars(
        select(CardAssignment)
        .where(CardAssignment.card_id == card.id)
        .order_by(CardAssignment.effective_on.desc(), CardAssignment.id.desc())
    ).all()
    names = user_names(db, {a.changed_by_id for a in assignments})
    blocked = delete_blocked_reason(db, card)
    return S.CardOut(
        id=card.id,
        status=card.status,
        allowed_transitions=list(TRANSITIONS[card.status]),
        name=card.name,
        employee_no=card.employee_no,
        email=_dec(card.email_enc),
        phone=_dec(card.phone_enc),
        gender=card.gender,
        employment_type=card.employment_type,
        memo=_dec(card.memo_enc),
        department=card.department,
        position=card.position,
        educations=[S.EducationIn.model_validate(e, from_attributes=True) for e in card.educations],
        careers=[S.CareerIn.model_validate(c, from_attributes=True) for c in card.careers],
        employments=[
            S.EmploymentOut(id=e.id, hired_on=e.hired_on, left_on=e.left_on, exit_reason=e.exit_reason, exit_memo=e.exit_memo)
            for e in reversed(card.employments)
        ],
        assignments=[
            S.AssignmentOut(
                effective_on=a.effective_on,
                department=a.department,
                position=a.position,
                changed_by=names.get(a.changed_by_id),
                changed_at=a.changed_at,
            )
            for a in assignments
        ],
        deletable=blocked is None,
        delete_blocked_reason=blocked,
        created_at=card.created_at,
        updated_at=card.updated_at,
        status_changed_at=card.status_changed_at,
    )


@router.post("/cards", response_model=S.CardOut, status_code=201)
def create_card(body: S.CardCreateIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """직원 등록. 카드는 항상 재직 상태로 만든다(spec 2장)."""
    _check_department(db, body.department)
    card = Card(status=ST_EMPLOYED, created_by_id=actor.id, department=body.department, position=body.position)
    _apply_base_fields(db, card, body)
    db.add(card)
    db.flush()
    db.add(CardEmployment(card_id=card.id, hired_on=body.hired_on))
    db.add(
        CardAssignment(
            card_id=card.id, effective_on=body.hired_on, department=body.department, position=body.position, changed_by_id=actor.id
        )
    )
    add_system_event(
        db,
        card,
        actor,
        "입사(인사카드 생성)",
        f"입사일 {body.hired_on}, {body.department} / {body.position}",
        {"to": ST_EMPLOYED, "category": "move"},
        occurred_on=body.hired_on,
    )
    db.commit()
    db.refresh(card)
    return card_out(db, card)


@router.get("/cards/{card_id}", response_model=S.CardOut)
def read_card(card_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return card_out(db, get_card(db, card_id))


@router.put("/cards/{card_id}", response_model=S.CardOut)
def update_card(card_id: int, body: S.CardUpdateIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    card = get_card(db, card_id)
    _apply_base_fields(db, card, body)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "같은 사번의 직원이 이미 있습니다.")
    db.refresh(card)
    return card_out(db, card)


# ======================= 상태 전환 =======================


def _current_employment(card: Card) -> CardEmployment | None:
    for e in card.employments:
        if e.left_on is None:
            return e
    return None


@router.post("/cards/{card_id}/status", response_model=S.CardOut)
def change_status(card_id: int, body: S.StatusChangeIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = get_card(db, card_id)
    before, after = card.status, body.to
    if after == before:
        raise _400("이미 같은 상태입니다.")
    if after not in TRANSITIONS[before]:
        raise _400(f"{STATUS_LABEL[before]}에서 {STATUS_LABEL[after]}(으)로는 바꿀 수 없습니다.")

    details: list[str] = []
    occurred = timeutil.today()
    if after == ST_EMPLOYED:  # 재입사
        missing = [label for label, v in (("입사일", body.hired_on), ("부서", body.department), ("보직", body.position)) if not v]
        if missing:
            raise _400(f"재입사 처리하려면 {', '.join(missing)}을(를) 입력해야 합니다.")
        _check_department(db, body.department)
        last = card.employments[-1] if card.employments else None
        if last and last.left_on and body.hired_on <= last.left_on:
            raise _400("재입사일은 이전 퇴사일 이후여야 합니다.")
        db.add(CardEmployment(card_id=card.id, hired_on=body.hired_on))
        card.department, card.position = body.department, body.position
        db.add(
            CardAssignment(
                card_id=card.id, effective_on=body.hired_on, department=body.department, position=body.position, changed_by_id=actor.id
            )
        )
        details.append(f"재입사일 {body.hired_on}, {body.department} / {body.position}")
        occurred = body.hired_on
    else:  # 퇴사
        if not body.left_on or not body.exit_reason:
            raise _400("퇴사 처리하려면 퇴사일과 퇴사 사유를 입력해야 합니다.")
        emp = _current_employment(card)
        if emp is None:
            raise _400("재직 기간 정보가 없습니다.")
        if body.left_on < emp.hired_on:
            raise _400("퇴사일은 입사일 이후여야 합니다.")
        emp.left_on, emp.exit_reason, emp.exit_memo = body.left_on, body.exit_reason, body.exit_memo
        details.append(f"퇴사일 {body.left_on}, 사유 {EXIT_REASONS[body.exit_reason]}")
        if body.exit_memo:
            details.append(f"퇴사 메모: {body.exit_memo}")
        occurred = body.left_on
    if body.memo:
        details.append(f"메모: {body.memo}")

    card.status = after
    card.status_changed_at = timeutil.utcnow()
    add_system_event(
        db,
        card,
        actor,
        status_change_title(before, after),
        "\n".join(details) or None,
        {"from": before, "to": after, "category": "move"},
        occurred_on=occurred,
    )
    db.commit()
    db.refresh(card)
    return card_out(db, card)


@router.post("/cards/{card_id}/assignment", response_model=S.CardOut)
def change_assignment(card_id: int, body: S.AssignmentIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """재직자의 부서·보직 변경. 이력으로 남긴다."""
    card = get_card(db, card_id)
    if card.status != ST_EMPLOYED:
        raise _400("재직 중인 직원만 부서·보직을 바꿀 수 있습니다.")
    if (card.department, card.position) == (body.department, body.position):
        raise _400("현재와 같은 부서·보직입니다.")
    _check_department(db, body.department, current=card.department)
    effective = body.effective_on or timeutil.today()
    before = f"{card.department} / {card.position}"
    card.department, card.position = body.department, body.position
    db.add(
        CardAssignment(
            card_id=card.id, effective_on=effective, department=body.department, position=body.position, changed_by_id=actor.id
        )
    )
    add_system_event(
        db,
        card,
        actor,
        "부서·보직 변경",
        f"{before} → {body.department} / {body.position}",
        {"assignment": True, "category": "move"},
        occurred_on=effective,
    )
    db.commit()
    db.refresh(card)
    return card_out(db, card)


# ======================= 수동 삭제 =======================

# 카드 삭제 직전에 이후 단계가 정리할 작업(예: 평가 파일 지우기)을 등록한다
before_card_delete: list = []


@router.post("/cards/{card_id}/delete", status_code=204)
def delete_card(card_id: int, body: S.DeleteIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """관리자 수동 파기(복구 불가). 카드 이름을 정확히 입력해야 한다. 파기 로그만 남긴다(spec 2장)."""
    card = get_card(db, card_id)
    if body.confirm_name.strip() != card.name:
        raise _400("확인용 이름이 카드 이름과 다릅니다.")
    blocked = delete_blocked_reason(db, card)
    if blocked:
        raise _400(blocked)
    due_passed = card.status == ST_LEFT and blocked is None and not _is_recent_mistake(card)
    reason = "퇴사 후 보관 기간 경과에 따른 파기" if due_passed else "잘못 만든 카드 삭제"
    stored = [f.stored_name for f in db.scalars(select(CardFile).where(CardFile.card_id == card.id))]
    for hook in before_card_delete:
        stored += hook(db, card) or []
    db.add(DisposalLog(card_id=card.id, reason=reason, actor_id=actor.id))
    db.delete(card)
    db.commit()
    for name in stored:
        filestore.remove_file(name)


def _is_recent_mistake(card: Card) -> bool:
    from app.card.service import MISTAKE_DELETE_DAYS

    created = card.created_at.astimezone(timeutil.KST).date()
    return (timeutil.today() - created).days <= MISTAKE_DELETE_DAYS


# ======================= 파일(입사 서류·첨부) =======================


def file_out(f: CardFile, names: dict[int, str]) -> S.FileOut:
    return S.FileOut(
        id=f.id,
        category=f.category,
        doc_type=f.doc_type,
        employment_id=f.employment_id,
        original_name=f.original_name,
        content_type=f.content_type,
        size=f.size,
        previewable=f.content_type in filestore.PREVIEWABLE,
        uploaded_by=names.get(f.uploaded_by_id),
        uploaded_at=f.uploaded_at,
    )


@router.get("/cards/{card_id}/files", response_model=list[S.FileOut])
def list_files(card_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    get_card(db, card_id)
    rows = list(
        db.scalars(
            select(CardFile)
            .where(CardFile.card_id == card_id, CardFile.category.in_(FILE_CATEGORIES))
            .order_by(CardFile.uploaded_at.desc(), CardFile.id.desc())
        )
    )
    names = user_names(db, {f.uploaded_by_id for f in rows})
    return [file_out(f, names) for f in rows]


@router.post("/cards/{card_id}/files", response_model=S.FileOut, status_code=201)
async def upload_file(
    card_id: int,
    file: UploadFile = File(...),
    category: Literal["onboarding", "attachment"] = Form(...),
    doc_type: str | None = Form(None),
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
):
    card = get_card(db, card_id)
    if category == FILE_ONBOARDING:
        if doc_type not in DOC_TYPES:
            raise _400("서류 종류(이력서·자기소개서·포트폴리오·면접평가·기타)를 골라야 합니다.")
        count = db.scalar(
            select(func.count()).select_from(CardFile).where(CardFile.card_id == card.id, CardFile.category == FILE_ONBOARDING)
        )
        limit = get_settings().max_onboarding_files
        if (count or 0) >= limit:
            raise _400(f"입사 서류는 카드당 최대 {limit}개까지 첨부할 수 있습니다.")
    else:
        doc_type = None
    stored = await filestore.save_upload(file)
    emp = card.employments[-1] if card.employments else None
    f = CardFile(
        card_id=card.id,
        category=category,
        doc_type=doc_type,
        employment_id=emp.id if (emp and category == FILE_ONBOARDING) else None,
        original_name=stored.original_name,
        stored_name=stored.stored_name,
        content_type=stored.content_type,
        size=stored.size,
        uploaded_by_id=actor.id,
    )
    db.add(f)
    db.commit()
    db.refresh(f)
    return file_out(f, {actor.id: actor.name})


def get_file(db: Session, file_id: int) -> CardFile:
    f = db.get(CardFile, file_id)
    if f is None:
        raise _404("파일")
    return f


# 다운로드 감사 기록 등 확장점(E단계)
on_file_access: list = []


@router.get("/files/{file_id}/content")
def download_file(file_id: int, inline: bool = False, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """권한 확인 후 복호화해 내려준다. 미리보기(inline)는 PDF·이미지만."""
    from urllib.parse import quote

    f = get_file(db, file_id)
    data = filestore.read_file(f.stored_name)
    show_inline = inline and f.content_type in filestore.PREVIEWABLE
    for hook in on_file_access:
        hook(db, actor, f, "preview" if show_inline else "download")
    disp = "inline" if show_inline else "attachment"
    return Response(
        content=data,
        media_type=f.content_type,
        headers={
            "Content-Disposition": f"{disp}; filename*=UTF-8''{quote(f.original_name)}",
            "X-Content-Type-Options": "nosniff",
            # PDF 미리보기는 브라우저 내장 뷰어가 필요해 sandbox를 걸지 않는다
            "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
            + ("" if f.content_type == "application/pdf" else "; sandbox"),
            "Cache-Control": "no-store",
        },
    )


@router.delete("/files/{file_id}", status_code=204)
def delete_file(file_id: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """입사 서류·첨부파일 삭제. 평가 파일은 평가 화면에서 이전 버전으로 남긴다."""
    f = get_file(db, file_id)
    if f.category not in (*FILE_CATEGORIES, FILE_COUNSEL):
        raise _400("이 파일은 여기서 지울 수 없습니다.")
    card = get_card(db, f.card_id)
    label = "상담 첨부파일" if f.category == FILE_COUNSEL else DOC_TYPES.get(f.doc_type or "", "첨부파일")
    add_system_event(db, card, actor, "파일 삭제", f"{label}: {f.original_name}", {"category": "other", "file": True})
    stored = f.stored_name
    db.delete(f)
    db.commit()
    filestore.remove_file(stored)


# ======================= 이벤트 타임라인·휴지통 =======================


def _event_out(ev: CardEvent, names: dict[int, str]) -> S.EventOut:
    return S.EventOut(
        id=ev.id,
        card_id=ev.card_id,
        kind=ev.kind,
        occurred_on=ev.occurred_on,
        title=ev.title,
        content=ev.content,
        data=ev.data,
        created_by=names.get(ev.created_by_id),
        created_at=ev.created_at,
        updated_at=ev.updated_at,
        deleted_at=ev.deleted_at,
        deleted_by=names.get(ev.deleted_by_id),
        revisions=[
            S.EventRevisionOut(
                occurred_on=r.occurred_on, title=r.title, content=r.content, edited_by=names.get(r.edited_by_id), edited_at=r.edited_at
            )
            for r in ev.revisions
        ],
    )


def events_out(db: Session, events: list[CardEvent]) -> list[S.EventOut]:
    ids: set[int | None] = set()
    for ev in events:
        ids |= {ev.created_by_id, ev.deleted_by_id, *(r.edited_by_id for r in ev.revisions)}
    names = user_names(db, ids)
    return [_event_out(ev, names) for ev in events]


def _get_event(db: Session, event_id: int) -> CardEvent:
    ev = db.get(CardEvent, event_id)
    if ev is None:
        raise _404("이벤트")
    return ev


def _ensure_user_event(ev: CardEvent) -> None:
    if ev.kind == EVENT_SYSTEM:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "시스템 기록은 수정하거나 삭제할 수 없습니다.")


@router.get("/cards/{card_id}/events", response_model=list[S.EventOut])
def list_events(card_id: int, deleted: bool = False, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """타임라인(최신이 위). deleted=true면 이 카드의 '삭제된 이벤트'."""
    get_card(db, card_id)
    stmt = select(CardEvent).where(CardEvent.card_id == card_id)
    if deleted:
        stmt = stmt.where(CardEvent.deleted_at.is_not(None)).order_by(CardEvent.deleted_at.desc())
    else:
        stmt = stmt.where(CardEvent.deleted_at.is_(None)).order_by(
            CardEvent.occurred_on.desc(), CardEvent.created_at.desc(), CardEvent.id.desc()
        )
    return events_out(db, list(db.scalars(stmt)))


@router.post("/cards/{card_id}/events", response_model=S.EventOut, status_code=201)
def add_event(card_id: int, body: S.EventIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = get_card(db, card_id)
    ev = CardEvent(
        card_id=card.id, kind=EVENT_USER, occurred_on=body.occurred_on, title=body.title, content=body.content, created_by_id=actor.id
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return events_out(db, [ev])[0]


@router.patch("/events/{event_id}", response_model=S.EventOut)
def edit_event(event_id: int, body: S.EventIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    ev = _get_event(db, event_id)
    _ensure_user_event(ev)
    if ev.deleted_at is not None:
        raise _400("삭제된 이벤트는 복구한 뒤 수정하세요.")
    if (ev.occurred_on, ev.title, ev.content) != (body.occurred_on, body.title, body.content):
        db.add(CardEventRevision(event_id=ev.id, occurred_on=ev.occurred_on, title=ev.title, content=ev.content, edited_by_id=actor.id))
        ev.occurred_on, ev.title, ev.content = body.occurred_on, body.title, body.content
        ev.updated_at = timeutil.utcnow()
        db.commit()
        db.refresh(ev)
    return events_out(db, [ev])[0]


@router.delete("/events/{event_id}", response_model=S.EventOut)
def delete_event(event_id: int, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """휴지통으로 이동(소프트 삭제)."""
    ev = _get_event(db, event_id)
    _ensure_user_event(ev)
    if ev.deleted_at is None:
        ev.deleted_at = timeutil.utcnow()
        ev.deleted_by_id = actor.id
        db.commit()
        db.refresh(ev)
    return events_out(db, [ev])[0]


@router.post("/events/{event_id}/restore", response_model=S.EventOut)
def restore_event(event_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    ev = _get_event(db, event_id)
    if ev.deleted_at is not None:
        ev.deleted_at = None
        ev.deleted_by_id = None
        db.commit()
        db.refresh(ev)
    return events_out(db, [ev])[0]


@router.get("/trash/events", response_model=list[S.TrashEventOut])
def trash_events(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """설정 > 휴지통: 전체 카드의 삭제된 이벤트."""
    rows = db.execute(
        select(CardEvent, Card.name)
        .join(Card, Card.id == CardEvent.card_id)
        .where(CardEvent.deleted_at.is_not(None))
        .order_by(CardEvent.deleted_at.desc())
    ).all()
    events = events_out(db, [ev for ev, _ in rows])
    return [S.TrashEventOut(**e.model_dump(), card_name=name) for e, (_, name) in zip(events, rows)]
