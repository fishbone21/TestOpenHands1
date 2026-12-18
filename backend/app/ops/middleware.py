"""운영 보안 미들웨어: 허용 IP 검사와 감사 로그(수정·삭제·카드 조회).

- 허용 IP 목록이 켜져 있으면 목록 밖 IP의 /api 요청을 403으로 막고 접속 시도를 기록한다(같은 IP는 10분에 한 번).
- 성공한(2xx·3xx) 변경 요청과 카드 조회를 아래 표에 따라 감사 로그에 남긴다.
  파일 열람·연봉 표시·상담 열람은 각 화면의 확장점에서 따로 남긴다(app.ops.hooks).
"""
import json
import re
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.auth.sessions import client_ip
from app.card.models import Bonus, CardEvent, CardFile, Counsel, SalaryChange
from app.db import SessionLocal
from app.ops import audit, sysconf
from app.ops.audit import CAT_ACCOUNT, CAT_CHANGE, CAT_DELETE, CAT_SETTINGS, CAT_VIEW

# (메서드, 경로) → (분류, 행위 설명, 대상 표시 형식)
AUDIT_ROUTES: dict[tuple[str, str], tuple[str, str, str | None]] = {
    ("GET", "/api/cards/{card_id}"): (CAT_VIEW, "카드 조회", None),
    ("POST", "/api/cards"): (CAT_CHANGE, "직원 등록", None),
    ("PUT", "/api/cards/{card_id}"): (CAT_CHANGE, "기본 정보 수정", None),
    ("POST", "/api/cards/{card_id}/status"): (CAT_CHANGE, "재직 상태 변경", None),
    ("POST", "/api/cards/{card_id}/assignment"): (CAT_CHANGE, "부서·보직 변경", None),
    ("POST", "/api/cards/{card_id}/delete"): (CAT_DELETE, "카드 파기", None),
    ("POST", "/api/cards/{card_id}/files"): (CAT_CHANGE, "파일 업로드", None),
    ("DELETE", "/api/files/{file_id}"): (CAT_DELETE, "파일 삭제", "파일 #{file_id}"),
    ("POST", "/api/cards/{card_id}/events"): (CAT_CHANGE, "이벤트 추가", None),
    ("PATCH", "/api/events/{event_id}"): (CAT_CHANGE, "이벤트 수정", "이벤트 #{event_id}"),
    ("DELETE", "/api/events/{event_id}"): (CAT_DELETE, "이벤트 삭제(휴지통)", "이벤트 #{event_id}"),
    ("POST", "/api/events/{event_id}/restore"): (CAT_CHANGE, "이벤트 복구", "이벤트 #{event_id}"),
    ("PUT", "/api/cards/{card_id}/evaluations/{year}"): (CAT_CHANGE, "평가 저장", "{year} 평가"),
    ("POST", "/api/cards/{card_id}/evaluations/{year}/files"): (CAT_CHANGE, "평가 파일 업로드", "{year} 평가"),
    ("POST", "/api/evaluation-files/{file_id}/archive"): (CAT_CHANGE, "평가 파일 이전 버전 처리", "파일 #{file_id}"),
    ("POST", "/api/cards/{card_id}/salary-changes"): (CAT_CHANGE, "연봉 변경 추가", None),
    ("PUT", "/api/salary-changes/{sid}"): (CAT_CHANGE, "연봉 변경 수정", "연봉 #{sid}"),
    ("DELETE", "/api/salary-changes/{sid}"): (CAT_DELETE, "연봉 변경 삭제(휴지통)", "연봉 #{sid}"),
    ("POST", "/api/salary-changes/{sid}/restore"): (CAT_CHANGE, "연봉 변경 복구", "연봉 #{sid}"),
    ("POST", "/api/cards/{card_id}/bonuses"): (CAT_CHANGE, "보너스 추가", None),
    ("PUT", "/api/bonuses/{bid}"): (CAT_CHANGE, "보너스 수정", "보너스 #{bid}"),
    ("DELETE", "/api/bonuses/{bid}"): (CAT_DELETE, "보너스 삭제(휴지통)", "보너스 #{bid}"),
    ("POST", "/api/bonuses/{bid}/restore"): (CAT_CHANGE, "보너스 복구", "보너스 #{bid}"),
    ("POST", "/api/cards/{card_id}/counsels"): (CAT_CHANGE, "상담 추가", None),
    ("PUT", "/api/counsels/{cid}"): (CAT_CHANGE, "상담 수정", "상담 #{cid}"),
    ("DELETE", "/api/counsels/{cid}"): (CAT_DELETE, "상담 삭제(휴지통)", "상담 #{cid}"),
    ("POST", "/api/counsels/{cid}/restore"): (CAT_CHANGE, "상담 복구", "상담 #{cid}"),
    ("POST", "/api/counsels/{cid}/files"): (CAT_CHANGE, "상담 첨부 업로드", "상담 #{cid}"),
    ("PUT", "/api/raise-guidelines/{year}"): (CAT_SETTINGS, "권장 인상률 변경", "{year}년 표"),
    ("POST", "/api/departments"): (CAT_SETTINGS, "부서 추가", None),
    ("PATCH", "/api/departments/{dept_id}"): (CAT_SETTINGS, "부서 수정", "부서 #{dept_id}"),
    ("POST", "/api/departments/order"): (CAT_SETTINGS, "부서 순서 변경", None),
    ("DELETE", "/api/departments/{dept_id}"): (CAT_SETTINGS, "부서 삭제", "부서 #{dept_id}"),
    ("POST", "/api/admin/users"): (CAT_ACCOUNT, "관리자 초대", None),
    ("POST", "/api/admin/users/{user_id}/resend-invite"): (CAT_ACCOUNT, "초대 메일 재발송", "계정 #{user_id}"),
    ("POST", "/api/admin/users/{user_id}/send-reset"): (CAT_ACCOUNT, "비밀번호 재설정 메일 발송", "계정 #{user_id}"),
    ("POST", "/api/admin/users/{user_id}/disable"): (CAT_ACCOUNT, "계정 비활성화", "계정 #{user_id}"),
    ("POST", "/api/admin/users/{user_id}/enable"): (CAT_ACCOUNT, "계정 다시 활성화", "계정 #{user_id}"),
    ("POST", "/api/admin/users/{user_id}/reset-totp"): (CAT_ACCOUNT, "OTP 초기화", "계정 #{user_id}"),
    ("POST", "/api/auth/me/password"): (CAT_ACCOUNT, "내 비밀번호 변경", None),
    ("POST", "/api/auth/me/totp/confirm"): (CAT_ACCOUNT, "내 OTP 등록", None),
    ("POST", "/api/auth/me/totp/disable"): (CAT_ACCOUNT, "내 OTP 해제", None),
    ("POST", "/api/auth/invite/accept"): (CAT_ACCOUNT, "초대 수락(비밀번호 설정)", None),
    ("POST", "/api/auth/password-reset/confirm"): (CAT_ACCOUNT, "비밀번호 재설정", None),
}

# 경로 변수 → 카드를 찾을 모델(삭제 요청은 지워지기 전에 찾는다)
CARD_OF_PARAM = {"file_id": CardFile, "event_id": CardEvent, "sid": SalaryChange, "bid": Bonus, "cid": Counsel}

BLOCK_LOG_INTERVAL = 600  # 같은 IP의 차단 기록 간격(초)


def _card_of(params: dict) -> int | None:
    if "card_id" in params:
        try:
            return int(params["card_id"])
        except (TypeError, ValueError):
            return None
    for name, model in CARD_OF_PARAM.items():
        if name in params:
            with SessionLocal() as db:
                obj = db.get(model, int(params[name])) if str(params[name]).isdigit() else None
                return obj.card_id if obj else None
    return None


FILE_DELETE = re.compile(r"^/api/files/(\d+)$")


class OpsMiddleware:
    def __init__(self, app):
        self.app = app
        self._blocked_logged: dict[str, float] = {}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        request = Request(scope)
        ip = client_ip(request)
        token = audit.request_ip.set(ip)
        try:
            if scope["path"] != "/api/health":
                conf = await run_in_threadpool(sysconf.current)
                if not conf.ip_allowed(ip):
                    await self._log_blocked(ip)
                    resp = JSONResponse(
                        {"detail": f"허용되지 않은 IP({ip})에서 접속했습니다. 사내망 또는 회사 VPN으로 접속하세요."},
                        status_code=403,
                    )
                    return await resp(scope, receive, send)

            method = scope["method"]
            if method == "GET" and not scope["path"].startswith("/api/cards/"):
                return await self.app(scope, receive, send)  # 조회는 카드 조회만 여기서 남긴다

            # 파일 삭제는 지워지기 전에 카드를 찾아 둔다
            pre_card = None
            m = FILE_DELETE.match(scope["path"])
            if method == "DELETE" and m:
                pre_card = await run_in_threadpool(_card_of, {"file_id": m.group(1)})

            status_box = {"code": 500}
            body = bytearray()
            capture = method == "POST" and scope["path"] == "/api/cards"

            async def send_wrapper(message):
                if message["type"] == "http.response.start":
                    status_box["code"] = message["status"]
                elif capture and message["type"] == "http.response.body":
                    body.extend(message.get("body", b""))
                await send(message)

            await self.app(scope, receive, send_wrapper)
            if status_box["code"] >= 400:
                return
            route = scope.get("route")
            path = getattr(route, "path", None)
            spec = AUDIT_ROUTES.get((method, path or ""))
            if spec is None:
                return
            params = dict(scope.get("path_params") or {})
            if capture:
                try:
                    card_id = int(json.loads(bytes(body))["id"])
                except Exception:
                    card_id = None
            else:
                card_id = pre_card if pre_card is not None else await run_in_threadpool(_card_of, params)
            category, label, target_fmt = spec
            target = target_fmt.format(**params) if target_fmt else None
            user = scope.get("state", {}).get("audit_user")
            action = "card_view" if category == CAT_VIEW else category

            def write():
                if user is not None:
                    audit.request_user.set(user)
                audit.record(category, action, label, card_id=card_id, target=target, ip=ip)

            await run_in_threadpool(write)
        finally:
            audit.request_ip.reset(token)

    async def _log_blocked(self, ip: str | None) -> None:
        key = ip or "?"
        now = time.monotonic()
        last = self._blocked_logged.get(key)
        if last is not None and now - last < BLOCK_LOG_INTERVAL:
            return
        self._blocked_logged[key] = now
        await run_in_threadpool(lambda: audit.record_access(audit.IP_BLOCKED, ip=ip))
