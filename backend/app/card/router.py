"""인사카드 API: 카드, 폴더, 상태 전환, 이벤트 타임라인·휴지통, 연도별 평가, 수동 삭제.

2단계에서는 카드 기능을 관리자만 쓴다. 사용자 읽기 권한(카드·폴더 단위)은 4단계에서 추가되며,
그 전까지 사용자에게 목록은 빈 결과로, 카드 상세는 403으로 응답한다.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Select, and_, case, exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.admin.models import User
from app.auth.sessions import current_user, require_admin
from app.card import schemas as S
from app.card.models import (
    EVENT_SYSTEM,
    EVENT_USER,
    EXIT_REASONS,
    ST_APPLYING,
    ST_EMPLOYED,
    ST_LEFT,
    ST_ON_HOLD,
    ST_REJECTED,
    STATUS_LABEL,
    STATUSES,
    TRANSITIONS,
    Card,
    CardActivity,
    CardAssignment,
    CardCareer,
    CardEducation,
    CardEmployment,
    CardEvaluation,
    CardEvaluationRevision,
    CardEvent,
    CardEventRevision,
    CardProject,
    DisposalLog,
    Folder,
)
from app.card.service import (
    add_system_event,
    compute_gaps,
    gap_reference,
    normalize_email,
    normalize_phone,
    sort_careers_latest_first,
    sort_educations_latest_first,
    status_change_title,
)
from app.common import timeutil
from app.common.crypto import blind_index, decrypt, encrypt
from app.db import get_db

router = APIRouter(prefix="/api", tags=["card"])

PAGE_SIZE = 50  # spec 6장: 한 페이지 50건


def _404(what: str = "인사카드") -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what}을(를) 찾을 수 없습니다.")


def _400(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, msg)


def _user_names(db: Session, ids: set[int | None]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u.name for u in db.scalars(select(User).where(User.id.in_(ids)))}


# ======================= 폴더 =======================


def _folder_path(db: Session, folder: Folder | None) -> str | None:
    if folder is None:
        return None
    if folder.parent_id:
        parent = db.get(Folder, folder.parent_id)
        return f"{parent.name} > {folder.name}" if parent else folder.name
    return folder.name


def _get_folder(db: Session, folder_id: int) -> Folder:
    f = db.get(Folder, folder_id)
    if f is None:
        raise _404("폴더")
    return f


@router.get("/folders", response_model=S.FolderTreeOut)
def list_folders(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not user.is_admin:
        return S.FolderTreeOut(folders=[], total=0, unfiled=0)
    counts = dict(db.execute(select(Card.folder_id, func.count()).group_by(Card.folder_id)).all())
    folders = db.scalars(select(Folder).order_by(Folder.name)).all()
    return S.FolderTreeOut(
        folders=[S.FolderOut(id=f.id, name=f.name, parent_id=f.parent_id, card_count=counts.get(f.id, 0)) for f in folders],
        total=sum(counts.values()),
        unfiled=counts.get(None, 0),
    )


def _ensure_unique_folder(db: Session, parent_id: int | None, name: str, exclude: int | None = None) -> None:
    q = select(Folder).where(Folder.name == name, Folder.parent_id.is_(None) if parent_id is None else Folder.parent_id == parent_id)
    if exclude:
        q = q.where(Folder.id != exclude)
    if db.scalar(q) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "같은 위치에 같은 이름의 폴더가 있습니다.")


@router.post("/folders", response_model=S.FolderOut, status_code=201)
def create_folder(body: S.FolderIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if body.parent_id is not None:
        parent = _get_folder(db, body.parent_id)
        if parent.parent_id is not None:
            raise _400("폴더는 2단계까지만 만들 수 있습니다.")
    _ensure_unique_folder(db, body.parent_id, body.name)
    f = Folder(name=body.name, parent_id=body.parent_id)
    db.add(f)
    db.commit()
    return S.FolderOut(id=f.id, name=f.name, parent_id=f.parent_id, card_count=0)


@router.patch("/folders/{folder_id}", response_model=S.FolderOut)
def rename_folder(folder_id: int, body: S.FolderRenameIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    f = _get_folder(db, folder_id)
    _ensure_unique_folder(db, f.parent_id, body.name, exclude=f.id)
    f.name = body.name
    db.commit()
    count = db.scalar(select(func.count()).select_from(Card).where(Card.folder_id == f.id)) or 0
    return S.FolderOut(id=f.id, name=f.name, parent_id=f.parent_id, card_count=count)


@router.delete("/folders/{folder_id}", status_code=204)
def delete_folder(folder_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    f = _get_folder(db, folder_id)
    if db.scalar(select(func.count()).select_from(Card).where(Card.folder_id == f.id)):
        raise _400("카드가 들어 있는 폴더는 삭제할 수 없습니다. 카드를 먼저 옮기세요.")
    if db.scalar(select(func.count()).select_from(Folder).where(Folder.parent_id == f.id)):
        raise _400("하위 폴더가 있는 폴더는 삭제할 수 없습니다.")
    db.delete(f)
    db.commit()


# ======================= 카드 목록·검색 =======================

SortKey = Literal["name", "status", "folder", "school", "recent_company", "date"]


def _list_columns():
    """목록 열(학교·최근 회사·날짜·폴더)을 정렬·표시용 서브쿼리로 만든다."""
    school = (
        select(CardEducation.school)
        .where(CardEducation.card_id == Card.id)
        .order_by(CardEducation.sort)
        .limit(1)
        .correlate(Card)
        .scalar_subquery()
    )
    company = (
        select(CardCareer.company)
        .where(CardCareer.card_id == Card.id)
        .order_by(CardCareer.sort)
        .limit(1)
        .correlate(Card)
        .scalar_subquery()
    )
    hired = (
        select(func.max(CardEmployment.hired_on))
        .where(CardEmployment.card_id == Card.id)
        .correlate(Card)
        .scalar_subquery()
    )
    the_date = case((Card.status.in_([ST_EMPLOYED, ST_LEFT]), hired), else_=Card.applied_on)
    F = aliased(Folder)
    P = aliased(Folder)
    folder_path = case(
        (F.parent_id.is_(None), F.name),
        else_=P.name + " > " + F.name,
    )
    return school, company, the_date, folder_path, F, P


def _like(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _search_filter(q: str):
    """spec 6장: 이름, 학교명, 회사명, 프로젝트명으로 검색."""
    pat = _like(q)
    return or_(
        Card.name.ilike(pat, escape="\\"),
        exists().where(CardEducation.card_id == Card.id, CardEducation.school.ilike(pat, escape="\\")),
        exists().where(CardCareer.card_id == Card.id, CardCareer.company.ilike(pat, escape="\\")),
        exists().where(CardProject.card_id == Card.id, CardProject.name.ilike(pat, escape="\\")),
    )


@router.get("/cards", response_model=S.CardListOut)
def list_cards(
    q: str = Query("", max_length=100),
    status_: Literal[STATUSES] | None = Query(None, alias="status"),  # type: ignore[valid-type]
    folder_id: int | None = None,
    unfiled: bool = False,
    sort: SortKey = "date",
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    if not user.is_admin:
        # 4단계(카드·폴더 읽기 권한) 전까지 사용자는 볼 수 있는 카드가 없다
        return S.CardListOut(items=[], total=0, page=page, page_size=PAGE_SIZE)

    school, company, the_date, folder_path, F, P = _list_columns()
    stmt: Select = (
        select(Card, school.label("school"), company.label("company"), the_date.label("the_date"), folder_path.label("folder_path"))
        .outerjoin(F, F.id == Card.folder_id)
        .outerjoin(P, P.id == F.parent_id)
    )
    conds = []
    if q.strip():
        conds.append(_search_filter(q.strip()))
    if status_:
        conds.append(Card.status == status_)
    if unfiled:
        conds.append(Card.folder_id.is_(None))
    elif folder_id is not None:
        # 상위 폴더를 고르면 하위 폴더의 카드도 함께 보여준다
        conds.append(or_(Card.folder_id == folder_id, F.parent_id == folder_id))
    if conds:
        stmt = stmt.where(and_(*conds))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_col = {
        "name": Card.name,
        "status": case({s: i for i, s in enumerate(STATUSES)}, value=Card.status),
        "folder": folder_path,
        "school": school,
        "recent_company": company,
        "date": the_date,
    }[sort]
    primary = sort_col.asc().nulls_last() if order == "asc" else sort_col.desc().nulls_last()
    stmt = stmt.order_by(primary, Card.name.asc(), Card.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)

    items = []
    for card, sch, comp, dt, fpath in db.execute(stmt).all():
        items.append(
            S.CardListItem(
                id=card.id,
                name=card.name,
                status=card.status,
                folder_id=card.folder_id,
                folder=fpath,
                school=sch,
                recent_company=comp,
                date=dt,
                date_kind="hired" if card.status in (ST_EMPLOYED, ST_LEFT) else "applied",
            )
        )
    return S.CardListOut(items=items, total=total, page=page, page_size=PAGE_SIZE)


# ======================= 카드 생성·조회·수정 =======================


def _get_card(db: Session, card_id: int) -> Card:
    card = db.get(Card, card_id)
    if card is None:
        raise _404()
    return card


def _apply_card_fields(db: Session, card: Card, body: S.CardIn) -> None:
    if body.folder_id is not None:
        _get_folder(db, body.folder_id)
    card.name = body.name
    card.folder_id = body.folder_id
    card.email_enc = encrypt(body.email) if body.email else None
    card.email_index = blind_index(normalize_email(body.email)) if body.email else None
    card.phone_enc = encrypt(body.phone) if body.phone else None
    card.phone_index = blind_index(normalize_phone(body.phone)) if body.phone else None
    card.apply_channel = body.apply_channel
    card.applied_on = body.applied_on
    card.gender = body.gender
    card.github_url = body.github_url
    card.gap_override = body.gap_override

    educations = sort_educations_latest_first([CardEducation(**e.model_dump()) for e in body.educations])
    careers = sort_careers_latest_first([CardCareer(**c.model_dump()) for c in body.careers])
    for i, e in enumerate(educations):
        e.sort = i
    for i, c in enumerate(careers):
        c.sort = i
    card.educations = educations
    card.careers = careers
    card.activities = [CardActivity(sort=i, **a.model_dump()) for i, a in enumerate(body.activities)]
    card.projects = [CardProject(sort=i, **p.model_dump()) for i, p in enumerate(body.projects)]


def _card_out(db: Session, card: Card) -> S.CardOut:
    gap = compute_gaps(card.educations, card.activities, card.careers, gap_reference(card))
    assignments = db.scalars(
        select(CardAssignment).where(CardAssignment.card_id == card.id).order_by(CardAssignment.changed_at.desc(), CardAssignment.id.desc())
    ).all()
    names = _user_names(db, {a.changed_by_id for a in assignments})
    return S.CardOut(
        id=card.id,
        status=card.status,
        allowed_transitions=list(TRANSITIONS[card.status]),
        folder_id=card.folder_id,
        folder=_folder_path(db, card.folder),
        name=card.name,
        email=decrypt(card.email_enc) if card.email_enc else None,
        phone=decrypt(card.phone_enc) if card.phone_enc else None,
        apply_channel=card.apply_channel,
        applied_on=card.applied_on,
        gender=card.gender,
        github_url=card.github_url,
        gap_override=card.gap_override,
        hold_reason=card.hold_reason,
        hold_review_on=card.hold_review_on,
        department=card.department,
        position=card.position,
        educations=[S.EducationIn.model_validate(e, from_attributes=True) for e in card.educations],
        activities=[S.ActivityIn.model_validate(a, from_attributes=True) for a in card.activities],
        careers=[S.CareerIn.model_validate(c, from_attributes=True) for c in card.careers],
        projects=[S.ProjectIn.model_validate(p, from_attributes=True) for p in card.projects],
        gap=S.GapResultOut(
            gaps=[S.GapOut(start_ym=g.start_ym, end_ym=g.end_ym, months=g.months) for g in gap.gaps],
            unclear=gap.unclear,
            reference_ym=gap.reference_ym,
            override=card.gap_override,
        ),
        employments=[
            S.EmploymentOut(id=e.id, hired_on=e.hired_on, left_on=e.left_on, exit_reason=e.exit_reason, exit_memo=e.exit_memo)
            for e in reversed(card.employments)
        ],
        assignments=[
            S.AssignmentOut(department=a.department, position=a.position, changed_by=names.get(a.changed_by_id), changed_at=a.changed_at)
            for a in assignments
        ],
        created_at=card.created_at,
        updated_at=card.updated_at,
        status_changed_at=card.status_changed_at,
    )


@router.post("/cards", response_model=S.CardOut, status_code=201)
def create_card(body: S.CardIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """수동 카드 생성. 새 카드는 항상 지원중으로 시작한다."""
    card = Card(status=ST_APPLYING, created_by_id=actor.id)
    _apply_card_fields(db, card, body)
    db.add(card)
    db.flush()
    add_system_event(db, card, actor, "인사카드 생성", None, {"to": ST_APPLYING})
    db.commit()
    db.refresh(card)
    return _card_out(db, card)


@router.get("/cards/{card_id}", response_model=S.CardOut)
def get_card(card_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _card_out(db, _get_card(db, card_id))


@router.put("/cards/{card_id}", response_model=S.CardOut)
def update_card(card_id: int, body: S.CardIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    card = _get_card(db, card_id)
    _apply_card_fields(db, card, body)
    db.commit()
    db.refresh(card)
    return _card_out(db, card)


@router.post("/cards/{card_id}/move", response_model=S.CardOut)
def move_card(card_id: int, body: S.MoveIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = _get_card(db, card_id)
    before = _folder_path(db, card.folder) or "미분류"
    if body.folder_id is not None:
        _get_folder(db, body.folder_id)
    card.folder_id = body.folder_id
    db.flush()
    db.refresh(card)
    after = _folder_path(db, card.folder) or "미분류"
    if before != after:
        add_system_event(db, card, actor, "폴더 이동", f"{before} → {after}", {"folder_from": before, "folder_to": after})
    db.commit()
    return _card_out(db, card)


# ======================= 상태 전환 =======================


def _current_employment(card: Card) -> CardEmployment | None:
    for e in card.employments:
        if e.left_on is None:
            return e
    return None


@router.post("/cards/{card_id}/status", response_model=S.CardOut)
def change_status(card_id: int, body: S.StatusChangeIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = _get_card(db, card_id)
    before, after = card.status, body.to
    if after == before:
        raise _400("이미 같은 상태입니다.")
    if after not in TRANSITIONS[before]:
        raise _400(f"{STATUS_LABEL[before]}에서 {STATUS_LABEL[after]}(으)로는 바꿀 수 없습니다.")

    details: list[str] = []
    if after == ST_EMPLOYED:
        missing = [label for label, v in (("입사일", body.hired_on), ("부서", body.department), ("보직", body.position)) if not v]
        if missing:
            raise _400(f"재직으로 바꾸려면 {', '.join(missing)}을(를) 입력해야 합니다.")
        last = card.employments[-1] if card.employments else None
        if last and last.left_on and body.hired_on <= last.left_on:
            raise _400("재입사일은 이전 퇴사일 이후여야 합니다.")
        db.add(CardEmployment(card_id=card.id, hired_on=body.hired_on))
        card.department, card.position = body.department, body.position
        db.add(CardAssignment(card_id=card.id, department=body.department, position=body.position, changed_by_id=actor.id))
        details.append(f"{'재입사' if before == ST_LEFT else '입사'}일 {body.hired_on}, {body.department} / {body.position}")
    elif after == ST_LEFT:
        if not body.left_on or not body.exit_reason:
            raise _400("퇴사로 바꾸려면 퇴사일과 퇴사 사유를 입력해야 합니다.")
        emp = _current_employment(card)
        if emp is None:
            raise _400("재직 기간 정보가 없습니다.")
        if body.left_on < emp.hired_on:
            raise _400("퇴사일은 입사일 이후여야 합니다.")
        emp.left_on, emp.exit_reason, emp.exit_memo = body.left_on, body.exit_reason, body.exit_memo
        details.append(f"퇴사일 {body.left_on}, 사유 {EXIT_REASONS[body.exit_reason]}")
        if body.exit_memo:
            details.append(f"퇴사 메모: {body.exit_memo}")
    elif after == ST_ON_HOLD:
        if not body.hold_reason or not body.hold_review_on:
            raise _400("보류로 바꾸려면 사유와 재검토일을 입력해야 합니다.")
        card.hold_reason, card.hold_review_on = body.hold_reason, body.hold_review_on
        details.append(f"보류 사유: {body.hold_reason} (재검토일 {body.hold_review_on})")
    if before == ST_ON_HOLD:
        card.hold_reason, card.hold_review_on = None, None
    if before == ST_REJECTED and after == ST_APPLYING:
        details.append("재지원")
    if body.memo:
        details.append(f"메모: {body.memo}")

    card.status = after
    card.status_changed_at = timeutil.utcnow()
    add_system_event(
        db, card, actor, status_change_title(before, after), "\n".join(details) or None, {"from": before, "to": after}
    )
    db.commit()
    db.refresh(card)
    return _card_out(db, card)


@router.post("/cards/{card_id}/assignment", response_model=S.CardOut)
def change_assignment(card_id: int, body: S.AssignmentIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """재직자의 부서·보직 변경. 이력으로 남긴다."""
    card = _get_card(db, card_id)
    if card.status != ST_EMPLOYED:
        raise _400("재직 중인 카드만 부서·보직을 바꿀 수 있습니다.")
    if (card.department, card.position) == (body.department, body.position):
        raise _400("현재와 같은 부서·보직입니다.")
    before = f"{card.department} / {card.position}"
    card.department, card.position = body.department, body.position
    db.add(CardAssignment(card_id=card.id, department=body.department, position=body.position, changed_by_id=actor.id))
    add_system_event(
        db, card, actor, "부서·보직 변경", f"{before} → {body.department} / {body.position}", {"assignment": True}
    )
    db.commit()
    db.refresh(card)
    return _card_out(db, card)


# ======================= 수동 삭제 =======================


@router.post("/cards/{card_id}/delete", status_code=204)
def delete_card(card_id: int, body: S.DeleteIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    """관리자 수동 삭제(복구 불가). 카드 이름을 정확히 입력해야 한다. 파기 로그만 남긴다."""
    card = _get_card(db, card_id)
    if body.confirm_name.strip() != card.name:
        raise _400("확인용 이름이 카드 이름과 다릅니다.")
    reason = "지원자 반환·삭제 요청에 따른 즉시 파기" if body.reason == "applicant_request" else "관리자 수동 삭제"
    db.add(DisposalLog(card_id=card.id, reason=reason, actor_id=actor.id))
    db.delete(card)
    db.commit()


# ======================= 이벤트 타임라인·휴지통 =======================


def _event_out(db: Session, ev: CardEvent, names: dict[int, str] | None = None) -> S.EventOut:
    if names is None:
        names = _user_names(db, {ev.created_by_id, ev.deleted_by_id, *(r.edited_by_id for r in ev.revisions)})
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


def _events_out(db: Session, events: list[CardEvent]) -> list[S.EventOut]:
    ids: set[int | None] = set()
    for ev in events:
        ids |= {ev.created_by_id, ev.deleted_by_id, *(r.edited_by_id for r in ev.revisions)}
    names = _user_names(db, ids)
    return [_event_out(db, ev, names) for ev in events]


def _get_event(db: Session, event_id: int) -> CardEvent:
    ev = db.get(CardEvent, event_id)
    if ev is None:
        raise _404("이벤트")
    return ev


def _ensure_user_event(ev: CardEvent) -> None:
    if ev.kind == EVENT_SYSTEM:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "시스템 이벤트는 수정하거나 삭제할 수 없습니다.")


@router.get("/cards/{card_id}/events", response_model=list[S.EventOut])
def list_events(
    card_id: int,
    deleted: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """타임라인(최신이 위). deleted=true면 이 카드의 '삭제된 이벤트'."""
    _get_card(db, card_id)
    stmt = select(CardEvent).where(CardEvent.card_id == card_id)
    if deleted:
        stmt = stmt.where(CardEvent.deleted_at.is_not(None)).order_by(CardEvent.deleted_at.desc())
    else:
        stmt = stmt.where(CardEvent.deleted_at.is_(None)).order_by(
            CardEvent.occurred_on.desc(), CardEvent.created_at.desc(), CardEvent.id.desc()
        )
    return _events_out(db, list(db.scalars(stmt)))


@router.post("/cards/{card_id}/events", response_model=S.EventOut, status_code=201)
def add_event(card_id: int, body: S.EventIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    card = _get_card(db, card_id)
    ev = CardEvent(
        card_id=card.id, kind=EVENT_USER, occurred_on=body.occurred_on, title=body.title, content=body.content, created_by_id=actor.id
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return _event_out(db, ev)


@router.patch("/events/{event_id}", response_model=S.EventOut)
def edit_event(event_id: int, body: S.EventIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    ev = _get_event(db, event_id)
    _ensure_user_event(ev)
    if ev.deleted_at is not None:
        raise _400("삭제된 이벤트는 복구한 뒤 수정하세요.")
    if (ev.occurred_on, ev.title, ev.content) == (body.occurred_on, body.title, body.content):
        return _event_out(db, ev)
    # 수정 전 내용을 이력으로 남긴다
    db.add(CardEventRevision(event_id=ev.id, occurred_on=ev.occurred_on, title=ev.title, content=ev.content, edited_by_id=actor.id))
    ev.occurred_on, ev.title, ev.content = body.occurred_on, body.title, body.content
    ev.updated_at = timeutil.utcnow()
    db.commit()
    db.refresh(ev)
    return _event_out(db, ev)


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
    return _event_out(db, ev)


@router.post("/events/{event_id}/restore", response_model=S.EventOut)
def restore_event(event_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    ev = _get_event(db, event_id)
    if ev.deleted_at is not None:
        ev.deleted_at = None
        ev.deleted_by_id = None
        db.commit()
        db.refresh(ev)
    return _event_out(db, ev)


@router.get("/trash/events", response_model=list[S.TrashEventOut])
def trash(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """설정 > 휴지통: 전체 카드의 삭제된 이벤트."""
    rows = db.execute(
        select(CardEvent, Card.name)
        .join(Card, Card.id == CardEvent.card_id)
        .where(CardEvent.deleted_at.is_not(None))
        .order_by(CardEvent.deleted_at.desc())
    ).all()
    events = _events_out(db, [ev for ev, _ in rows])
    return [S.TrashEventOut(**e.model_dump(), card_name=name) for e, (_, name) in zip(events, rows)]


# ======================= 연도별 평가 =======================


def _evaluation_years(card: Card) -> tuple[list[int], bool]:
    """입력 가능한 연도: 첫 입사 연도 ~ 올해(퇴사자는 마지막 퇴사 연도까지). 연도를 코드에 고정하지 않는다."""
    if not card.employments or card.status not in (ST_EMPLOYED, ST_LEFT):
        return [], False
    first = min(e.hired_on.year for e in card.employments)
    if card.status == ST_EMPLOYED:
        last = timeutil.today().year
    else:
        last = max(e.left_on.year for e in card.employments if e.left_on)
    return list(range(max(last, first), first - 1, -1)), True


def _evaluation_out(ev: CardEvaluation, names: dict[int, str]) -> S.EvaluationOut:
    return S.EvaluationOut(
        year=ev.year,
        grade=ev.grade,
        comment=ev.comment,
        updated_by=names.get(ev.updated_by_id),
        updated_at=ev.updated_at,
        revisions=[
            S.EvaluationRevisionOut(grade=r.grade, comment=r.comment, edited_by=names.get(r.edited_by_id), edited_at=r.edited_at)
            for r in ev.revisions
        ],
    )


def _evaluations_out(db: Session, card: Card) -> S.EvaluationsOut:
    years, editable = _evaluation_years(card)
    evs = db.scalars(select(CardEvaluation).where(CardEvaluation.card_id == card.id).order_by(CardEvaluation.year.desc())).all()
    ids: set[int | None] = set()
    for e in evs:
        ids |= {e.updated_by_id, *(r.edited_by_id for r in e.revisions)}
    names = _user_names(db, ids)
    return S.EvaluationsOut(editable=editable, years=years, items=[_evaluation_out(e, names) for e in evs])


@router.get("/cards/{card_id}/evaluations", response_model=S.EvaluationsOut)
def list_evaluations(card_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """평가는 관리자만 입력·조회한다(spec 5장)."""
    return _evaluations_out(db, _get_card(db, card_id))


@router.put("/cards/{card_id}/evaluations/{year}", response_model=S.EvaluationsOut)
def save_evaluation(
    card_id: int, year: int, body: S.EvaluationIn, db: Session = Depends(get_db), actor: User = Depends(require_admin)
):
    card = _get_card(db, card_id)
    years, editable = _evaluation_years(card)
    if not editable:
        raise _400("재직 이력이 있는 카드만 평가를 입력할 수 있습니다.")
    if year not in years:
        raise _400(f"평가 연도는 {years[-1]}년부터 {years[0]}년까지 입력할 수 있습니다.")
    ev = db.scalar(select(CardEvaluation).where(CardEvaluation.card_id == card.id, CardEvaluation.year == year))
    if ev is None:
        db.add(CardEvaluation(card_id=card.id, year=year, grade=body.grade, comment=body.comment, updated_by_id=actor.id))
    elif (ev.grade, ev.comment) != (body.grade, body.comment):
        db.add(CardEvaluationRevision(evaluation_id=ev.id, grade=ev.grade, comment=ev.comment, edited_by_id=actor.id))
        ev.grade, ev.comment = body.grade, body.comment
        ev.updated_by_id = actor.id
        ev.updated_at = timeutil.utcnow()
    db.commit()
    db.expire_all()
    return _evaluations_out(db, card)
