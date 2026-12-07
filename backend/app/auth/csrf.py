"""CSRF 방어: 이중 제출 쿠키. 변경 요청은 쿠키 값과 같은 X-CSRF-Token 헤더가 있어야 한다."""
import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.auth.sessions import CSRF_COOKIE, CSRF_HEADER
from app.config import get_settings

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cookie = request.cookies.get(CSRF_COOKIE)
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api/"):
            header = request.headers.get(CSRF_HEADER)
            if not cookie or not header or not secrets.compare_digest(cookie, header):
                return JSONResponse({"detail": "보안 토큰이 유효하지 않습니다. 새로고침 후 다시 시도하세요."}, 403)
        response = await call_next(request)
        if not cookie:
            response.set_cookie(
                CSRF_COOKIE,
                secrets.token_urlsafe(32),
                httponly=False,  # 프론트엔드가 읽어 헤더로 보낸다
                secure=get_settings().cookie_secure,
                samesite="strict",
                path="/",
            )
        return response
