from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth import AuthRuntime
from app.clock import Clock, SystemClock
from app.config import Settings, get_settings
from app.database import Database
from app.routers import auth, decks, events, health, materials, preferences, revision, sessions, stats, weaknesses


def create_app(
    settings: Settings | None = None,
    auth_runtime: AuthRuntime | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    resolved = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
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
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(decks.router)
    app.include_router(materials.router)
    app.include_router(sessions.router)
    app.include_router(preferences.router)
    app.include_router(weaknesses.router)
    app.include_router(revision.router)
    app.include_router(stats.router)
    app.include_router(events.router)
    return app


app = create_app()
