from fastapi import FastAPI

from app.admin.router import router as admin_router
from app.auth.csrf import CSRFMiddleware
from app.auth.router import router as auth_router
from app.card.compensation import router as compensation_router
from app.card.counsels import router as counsel_router
from app.card.history import router as history_router
from app.card.evaluations import router as evaluation_router
from app.card.router import router as card_router
from app.ops import hooks as ops_hooks
from app.ops.middleware import OpsMiddleware
from app.ops.router import router as ops_router


def create_app() -> FastAPI:
    app = FastAPI(title="인사카드", version="0.2", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CSRFMiddleware)
    # 가장 바깥: 허용 IP 검사와 감사 로그(CSRF 검사보다 먼저 IP를 막는다)
    app.add_middleware(OpsMiddleware)
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(card_router)
    app.include_router(evaluation_router)
    app.include_router(compensation_router)
    app.include_router(counsel_router)
    app.include_router(history_router)
    app.include_router(ops_router)
    ops_hooks.install()
    return app


app = create_app()
