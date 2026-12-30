from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas import HsCodeOut, RegionOut, TaxQuoteIn, TaxQuoteOut
from app.services import core

router = APIRouter(prefix="/api/v1", tags=["元数据与税费"])


@router.get("/meta/regions")
async def regions(session: AsyncSession = Depends(get_session)) -> dict:
    rows = await core.meta_regions(session)
    return {"items": [RegionOut.model_validate(row, from_attributes=True) for row in rows]}


@router.get("/meta/hs-codes")
async def hs_codes(session: AsyncSession = Depends(get_session)) -> dict:
    rows = await core.meta_hs_codes(session)
    return {"items": [HsCodeOut.model_validate(row, from_attributes=True) for row in rows]}


@router.post("/tax/quote", response_model=TaxQuoteOut)
async def tax_quote(payload: TaxQuoteIn, session: AsyncSession = Depends(get_session)) -> TaxQuoteOut:
    return await core.quote_tax(session, payload.hs_code, payload.declared_value_cents)
