from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import logical_now
from app.db import get_session
from app.schemas import ExpireRequest, ReconciliationReport
from app.services import core

router = APIRouter(prefix="/api/v1", tags=["维护与对账"])


@router.post("/maintenance/expire-supplements")
async def expire_supplements(
    request: Request,
    payload: ExpireRequest | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict:
    now = payload.now if payload and payload.now is not None else logical_now(request)
    return await core.expire_supplements(session, now)


@router.get("/reconciliation/{business_date}", response_model=ReconciliationReport)
async def reconciliation(
    business_date: dt.date, session: AsyncSession = Depends(get_session)
) -> ReconciliationReport:
    return await core.reconcile(session, business_date)
