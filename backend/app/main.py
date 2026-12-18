from fastapi import FastAPI

from app.admin.router import router as admin_router
from app.auth.csrf import CSRFMiddleware
from app.auth.router import router as auth_router
from app.card.compensation import router as compensation_router
from app.card.counsels import router as counsel_router
from app.card.history import router as history_router
from app.card.evaluations import router as evaluation_router
from app.card.router import router as card_router


def create_app() -> FastAPI:
    app = FastAPI(title="인사카드", version="0.2", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CSRFMiddleware)
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(card_router)
    app.include_router(evaluation_router)
    app.include_router(compensation_router)
    app.include_router(counsel_router)
    app.include_router(history_router)
    return app


app = create_app()
