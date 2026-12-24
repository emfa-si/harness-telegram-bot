"""Health and operator endpoints (FR-020, FR-021)."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, StrictInt, StrictStr

from app.config import Settings
from app.store import AskConflict, Store

STALE_AFTER = 300.0
AskHandler = Callable[[int | str, str, str], Awaitable[dict[str, Any]]]


class AskBody(BaseModel):
    issue: StrictInt | StrictStr
    request_id: StrictStr
    what: StrictStr


@dataclass
class HealthState:
    started_at: float = field(default_factory=time.time)
    poller_alive: bool = False
    last_update_at: float | None = None
    sse_connected: bool = False
    last_sse_at: float | None = None
    agent_ok: bool = False
    backend: str = "opencode"
    rejections: int = 0

    def note_update(self) -> None:
        self.last_update_at = time.time()

    def note_sse(self, connected: bool) -> None:
        self.sse_connected = connected
        if connected:
            self.last_sse_at = time.time()

    def payload(self) -> tuple[dict[str, Any], bool]:
        now = time.time()
        silent_for = now - self.last_update_at if self.last_update_at else None
        # Silence is normal: a bot nobody talks to receives no updates. Health
        # tracks whether polling is alive, and reports staleness separately.
        healthy = bool(self.poller_alive)
        return (
            {
                "status": "ok" if healthy else "degraded",
                "backend": self.backend,
                "uptime_s": int(now - self.started_at),
                "poller_alive": self.poller_alive,
                "last_update_age_s": int(silent_for) if silent_for is not None else None,
                "stale": silent_for is not None and silent_for > STALE_AFTER,
                "sse_connected": self.sse_connected,
                "agent_ok": self.agent_ok,
                "rejections": self.rejections,
            },
            healthy,
        )


def create_app(
    settings: Settings,
    store: Store,
    state: HealthState,
    ask_handler: AskHandler | None = None,
) -> FastAPI:
    app = FastAPI(
        title="harness-telegram-bot",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/healthz")
    async def healthz(response: Response) -> dict[str, Any]:
        payload, healthy = state.payload()
        response.status_code = 200 if healthy else 503
        return payload

    @app.get("/readyz")
    async def readyz(response: Response) -> dict[str, Any]:
        ready = store.schema_version() > 0
        response.status_code = 200 if ready else 503
        return {"ready": ready, "schema_version": store.schema_version()}

    @app.get("/audit")
    async def audit(limit: int = 20) -> dict[str, Any]:
        limit = max(1, min(limit, 200))
        return {"turns": store.audit(limit)}

    if ask_handler is not None:

        @app.post("/internal/ask")
        async def internal_ask(body: AskBody) -> dict[str, Any]:
            try:
                return await ask_handler(body.issue, body.request_id, body.what)
            except AskConflict as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except RuntimeError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc

    return app
