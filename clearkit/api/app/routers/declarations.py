from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import logical_now
from app.db import get_session
from app.schemas import (
    BatchOut,
    DeclarationCreate,
    DeclarationOut,
    SupplementCreate,
    TaxDifferenceOut,
)
from app.services import core

router = APIRouter(prefix="/api/v1", tags=["申报"])


@router.post("/declarations", response_model=BatchOut)
async def create_declaration(
    payload: DeclarationCreate,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> BatchOut:
    out = await core.create_batch(session, payload, logical_now(request))
    response.status_code = 200 if out.idempotent_replay else 201
    return out


@router.get("/declarations")
async def declarations(
    request: Request,
    status: str | None = None,
    region: str | None = None,
    business_date: dt.date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await core.list_declarations(
        session,
        status=status,
        region=region,
        business_date=business_date,
        limit=limit,
        offset=offset,
    )


@router.get("/declarations/{declaration_no}", response_model=DeclarationOut)
async def declaration_detail(
    declaration_no: str, session: AsyncSession = Depends(get_session)
) -> DeclarationOut:
    return await core.get_declaration(session, declaration_no)


@router.post("/declarations/{declaration_no}/submit", response_model=DeclarationOut)
async def submit_declaration(
    declaration_no: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> DeclarationOut:
    return await core.submit_existing_declaration(session, declaration_no, logical_now(request))


@router.post("/declarations/{declaration_no}/supplements", response_model=DeclarationOut)
async def add_supplement(
    declaration_no: str,
    payload: SupplementCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> DeclarationOut:
    return await core.supplement_declaration(
        session, declaration_no, payload, logical_now(request)
    )


@router.post("/declarations/{declaration_no}/sync", response_model=DeclarationOut)
async def sync_declaration(
    declaration_no: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> DeclarationOut:
    return await core.sync_declaration(session, declaration_no, logical_now(request))


@router.get("/tax-differences", response_model=list[TaxDifferenceOut])
async def tax_differences(
    declaration_no: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> list[TaxDifferenceOut]:
    return await core.list_tax_differences(session, declaration_no)
