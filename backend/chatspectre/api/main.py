"""FastAPI app. Run with `uv run uvicorn chatspectre.api.main:app --reload --port 8000`."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..config import settings
from ..db import connect, init_db
from ..logs import mask_secrets
from . import routes_analysis, routes_channels, routes_streams, routes_tuning


@asynccontextmanager
async def lifespan(_: FastAPI):
    mask_secrets()
    conn = connect()
    init_db(conn)
    conn.close()
    yield


app = FastAPI(title="ChatSpectre", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(routes_channels.router)
app.include_router(routes_streams.router)
app.include_router(routes_analysis.router)
app.include_router(routes_tuning.router)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}
