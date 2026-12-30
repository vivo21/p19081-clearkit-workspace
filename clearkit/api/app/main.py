from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import callbacks, declarations, maintenance, meta

app = FastAPI(
    title="ClearKit 清关申报联调 API",
    version=settings.service_version,
    description="跨境物流清关申报、回执、补资料、税费与日终对账的本地联调沙箱。",
)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_origins=[],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(meta.router)
app.include_router(declarations.router)
app.include_router(callbacks.router)
app.include_router(maintenance.router)


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "service": "clearkit", "version": settings.service_version}
