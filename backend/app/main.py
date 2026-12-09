"""
FastAPI Application Entrypoint for Enterprise MCP Multi-Agent Copilot.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import approvals, audit, auth, copilot
from app.core.config import get_settings
from app.core.redis_client import rate_limiter
from app.db.database import AsyncSessionLocal, init_db
from app.db.seed import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    async with AsyncSessionLocal() as session:
        await seed_database(session)
    await rate_limiter.init()
    yield
    await rate_limiter.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        description=(
            "Production-grade Enterprise MCP Multi-Agent Copilot with RBAC, "
            "Human-in-the-Loop (HITL) write approvals, SQL/prompt-injection guardrails, "
            "and tamper-evident SSE audit streaming."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(copilot.router)
    app.include_router(approvals.router)
    app.include_router(audit.router)

    @app.get("/health", tags=["System"])
    async def health():
        return {
            "status": "healthy",
            "service": settings.APP_NAME,
            "llm_mode": "groq-llama-3.3-70b" if settings.GROQ_API_KEY else "local-demo-fallback",
            "database": "postgresql" if settings.is_postgres else "sqlite-local",
            "rate_limiter": rate_limiter.backend_name,
        }

    return app


app = create_app()
