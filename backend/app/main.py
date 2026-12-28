from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.auth import AuthRuntime, ensure_auth_secrets
from app.clock import Clock, SystemClock
from app.config import Settings, get_settings, is_production
from app.database import Database
from app.routers import auth, decks, events, health, materials, revision, sessions, stats, weaknesses


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/v1/auth"):
            response.headers["Cache-Control"] = "no-store"
        return response


def cors_allow_origins(settings: Settings) -> list[str]:
    raw = (settings.cors_allowed_origins or "").strip()
    if raw:
        return [item.strip() for item in raw.split(",") if item.strip()]
    if is_production():
        return []
    return ["*"]


def create_app(
    settings: Settings | None = None,
    auth_runtime: AuthRuntime | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    resolved = settings or get_settings()
    production = is_production()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        ensure_auth_secrets(resolved)
        app.state.settings = resolved
        app.state.db = Database(resolved)
        app.state.auth = auth_runtime or AuthRuntime(resolved)
        app.state.clock = clock or SystemClock()
        yield

    app = FastAPI(
        title="Micro-learn API",
        version="0.1.0",
        description="Turns uploaded notes into 60-second revision exercises.",
        lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_allow_origins(resolved),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(decks.router)
    app.include_router(materials.router)
    app.include_router(sessions.router)
    app.include_router(weaknesses.router)
    app.include_router(revision.router)
    app.include_router(stats.router)
    app.include_router(events.router)
    return app


app = create_app()
