"""ClearKit 申报服务核心。

初始工作区故意保留三类与中标承诺对应的缺口：申报提交没有服务端幂等、
超值订单不自动拆单、回执入口没有验签。verifier 的基线失败账在 EVIDENCE.md。
"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
from typing import Any

import httpx
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import (
    CallbackEvent,
    CallbackNonce,
    Declaration,
    HsCode,
    PlatformCircuit,
    Region,
    SubmissionBatch,
    SupplementRecord,
    TaxDifference,
)
from app.schemas import (
    BatchOut,
    CallbackAck,
    CallbackEventOut,
    CallbackPayload,
    DeclarationCreate,
    DeclarationOut,
    ExpireRequest,
    ReconciliationItem,
    ReconciliationReport,
    SupplementCreate,
    TaxDifferenceOut,
    TaxQuoteOut,
)

STATUS_VALUES = ("draft", "submitted", "inspecting", "released", "rejected", "returned")
TERMINAL_BASELINE = {"released", "rejected"}


def as_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(dt.timezone.utc)


def calc_tax(value_cents: int, rate_bp: int) -> int:
    """整数分按万分比计征，四舍五入到分。"""
    return (value_cents * rate_bp + 5000) // 10000


def request_fingerprint(payload: DeclarationCreate, business_date: dt.date) -> str:
    canonical = {
        "submission_no": payload.submission_no,
        "order_no": payload.order_no,
        "destination_region_code": payload.destination_region_code,
        "hs_code": payload.hs_code,
        "declared_value_cents": payload.declared_value_cents,
        "business_date": business_date.isoformat(),
        "submit": payload.submit,
    }
    return hashlib.sha256(
        json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _split_amounts(total_cents: int, limit_cents: int) -> list[int]:
    """初始实现：整单提交，不做自动拆单。"""
    return [total_cents]


def _transition_allowed(current: str, target: str) -> bool:
    allowed = {
        "draft": {"submitted"},
        "submitted": {"inspecting", "released", "rejected", "returned"},
        "inspecting": {"inspecting", "released", "rejected", "returned"},
        "released": set(),
        "rejected": set(),
        "returned": {"inspecting", "released", "rejected"},
    }
    return target in allowed.get(current, set())


async def _load_batch_out(
    session: AsyncSession, batch: SubmissionBatch, replay: bool = False
) -> BatchOut:
    result = await session.execute(
        select(Declaration).where(Declaration.batch_id == batch.id).order_by(Declaration.piece_no)
    )
    rows = result.scalars().all()
    return BatchOut(
        submission_no=batch.submission_no,
        receipt_no=batch.receipt_no,
        piece_count=batch.piece_count,
        status=batch.status,  # type: ignore[arg-type]
        idempotent_replay=replay,
        declarations=[DeclarationOut.model_validate(row) for row in rows],
    )


async def meta_regions(session: AsyncSession) -> list[Region]:
    return list((await session.execute(select(Region).order_by(Region.code))).scalars().all())


async def meta_hs_codes(session: AsyncSession) -> list[HsCode]:
    return list((await session.execute(select(HsCode).order_by(HsCode.code))).scalars().all())


async def quote_tax(session: AsyncSession, hs_code: str, value_cents: int) -> TaxQuoteOut:
    hs = await session.get(HsCode, hs_code)
    if hs is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "unknown_hs_code", "message": "商品编码不存在"},
        )
    return TaxQuoteOut(
        hs_code=hs.code,
        declared_value_cents=value_cents,
        tax_rate_bp=hs.tax_rate_bp,
        tax_cents=calc_tax(value_cents, hs.tax_rate_bp),
    )


async def _validate_submission(
    session: AsyncSession, payload: DeclarationCreate
) -> tuple[Region, HsCode]:
    region = await session.get(Region, payload.destination_region_code)
    if region is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "unknown_region", "message": "目的关区不存在"},
        )
    hs = await session.get(HsCode, payload.hs_code)
    if hs is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "unknown_hs_code", "message": "商品编码不存在"},
        )
    if region.code in (hs.restricted_regions or []):
        raise HTTPException(
            status_code=422,
            detail={"code": "destination_restricted", "message": "该商品编码在目的关区受限"},
        )
    return region, hs


async def create_batch(
    session: AsyncSession, payload: DeclarationCreate, now: dt.datetime
) -> BatchOut:
    now = as_utc(now)
    region, hs = await _validate_submission(session, payload)
    business_date = payload.business_date or now.date()
    amounts = _split_amounts(payload.declared_value_cents, region.max_declared_value_cents)
    batch = SubmissionBatch(
        submission_no=payload.submission_no,
        order_no=payload.order_no,
        region_code=region.code,
        hs_code=hs.code,
        total_value_cents=payload.declared_value_cents,
        business_date=business_date,
        request_fingerprint=request_fingerprint(payload, business_date),
        receipt_no=None,
        piece_count=len(amounts),
        status="draft",
        created_at=now,
        updated_at=now,
    )
    session.add(batch)
    await session.flush()
    declarations: list[Declaration] = []
    for index, amount in enumerate(amounts, start=1):
        declaration = Declaration(
            declaration_no=f"CLR-{payload.submission_no}-{batch.id:04d}-{index:02d}",
            submission_no=payload.submission_no,
            order_no=payload.order_no,
            batch_id=batch.id,
            region_code=region.code,
            hs_code=hs.code,
            business_date=business_date,
            piece_no=index,
            piece_count=len(amounts),
            declared_value_cents=amount,
            status="draft",
            version=1,
            receipt_no=None,
            expected_tax_cents=calc_tax(amount, hs.tax_rate_bp),
            platform_tax_cents=None,
            tax_difference_cents=0,
            supplement_due_at=None,
            created_at=now,
            updated_at=now,
        )
        session.add(declaration)
        declarations.append(declaration)
    await session.commit()
    if payload.submit:
        await submit_batch(session, batch, now)
        await session.refresh(batch)
    return await _load_batch_out(session, batch, replay=False)


class PlatformUnavailable(Exception):
    pass


class PlatformRejected(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


async def _call_platform_submit(
    pieces: list[Declaration], batch: SubmissionBatch, client: httpx.AsyncClient
) -> dict[str, Any]:
    payload = {
        "submission_no": batch.submission_no,
        "order_no": batch.order_no,
        "destination_region_code": batch.region_code,
        "hs_code": batch.hs_code,
        "business_date": batch.business_date.isoformat(),
        "pieces": [
            {
                "declaration_no": piece.declaration_no,
                "piece_no": piece.piece_no,
                "amount_cents": piece.declared_value_cents,
                "tax_cents": piece.expected_tax_cents,
            }
            for piece in pieces
        ],
    }
    for attempt in range(3):
        try:
            response = await client.post("/v1/declarations", json=payload)
        except httpx.HTTPError as exc:
            raise PlatformUnavailable(str(exc)) from exc
        if response.status_code == 429:
            if attempt == 2:
                raise PlatformUnavailable("platform rate limit did not clear")
            header = response.headers.get("Retry-After", "1")
            try:
                delay = float(header)
            except ValueError:
                delay = 1.0
            await asyncio.sleep(max(0.0, min(delay, 5.0)))
            continue
        if response.status_code >= 500:
            raise PlatformUnavailable(f"platform returned {response.status_code}")
        if response.status_code >= 400:
            raise PlatformRejected(response.status_code, response.text[:300])
        try:
            data = response.json()
        except ValueError as exc:
            raise PlatformUnavailable("platform returned non-json") from exc
        if not data.get("accepted"):
            raise PlatformRejected(409, str(data.get("rejection_reason", "platform rejected")))
        return data
    raise PlatformUnavailable("platform retries exhausted")


async def _load_circuit(session: AsyncSession, now: dt.datetime) -> PlatformCircuit:
    row = (
        await session.execute(
            select(PlatformCircuit).where(PlatformCircuit.id == 1).with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        row = PlatformCircuit(id=1, consecutive_failures=0, opened_at=None, updated_at=now)
        session.add(row)
        await session.flush()
    return row


async def submit_batch(session: AsyncSession, batch: SubmissionBatch, now: dt.datetime) -> None:
    now = as_utc(now)
    if batch.status == "submitted":
        return
    result = await session.execute(
        select(Declaration).where(Declaration.batch_id == batch.id).order_by(Declaration.piece_no)
    )
    pieces = list(result.scalars().all())
    circuit = await _load_circuit(session, now)
    if circuit.opened_at is not None:
        opened_at = as_utc(circuit.opened_at)
        if now < opened_at + dt.timedelta(seconds=settings.circuit_open_seconds):
            raise HTTPException(
                status_code=503,
                detail={"code": "platform_circuit_open", "message": "清关平台熔断中，请稍后再试"},
            )
        circuit.consecutive_failures = 0
        circuit.opened_at = None
    try:
        async with httpx.AsyncClient(
            base_url=settings.platform_url, timeout=settings.platform_timeout_seconds
        ) as client:
            data = await _call_platform_submit(pieces, batch, client)
    except PlatformUnavailable as exc:
        circuit.consecutive_failures += 1
        if circuit.consecutive_failures >= settings.circuit_failure_threshold:
            circuit.opened_at = now
        circuit.updated_at = now
        await session.commit()
        raise HTTPException(
            status_code=502,
            detail={"code": "platform_unavailable", "message": f"清关平台暂不可用：{exc}"},
        ) from exc
    except PlatformRejected as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail={"code": "platform_rejected", "message": exc.message},
        ) from exc

    piece_map = {item["declaration_no"]: item for item in data.get("pieces", [])}
    for piece in pieces:
        item = piece_map.get(piece.declaration_no, {})
        piece.status = "submitted"
        piece.receipt_no = item.get("receipt_no") or piece.receipt_no
        piece.updated_at = now
    batch.status = "submitted"
    batch.receipt_no = data.get("receipt_no")
    batch.updated_at = now
    circuit.consecutive_failures = 0
    circuit.opened_at = None
    circuit.updated_at = now
    await session.commit()


async def submit_existing_declaration(
    session: AsyncSession, declaration_no: str, now: dt.datetime
) -> DeclarationOut:
    declaration = (
        await session.execute(
            select(Declaration).where(Declaration.declaration_no == declaration_no)
        )
    ).scalar_one_or_none()
    if declaration is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "申报单不存在"})
    if declaration.status != "draft":
        raise HTTPException(
            status_code=409,
            detail={"code": "invalid_state", "message": "只有草稿可以提交"},
        )
    batch = await session.get(SubmissionBatch, declaration.batch_id)
    if batch is None:
        raise HTTPException(status_code=409, detail={"code": "invalid_state", "message": "批次不存在"})
    await submit_batch(session, batch, now)
    await session.refresh(declaration)
    return DeclarationOut.model_validate(declaration)


async def list_declarations(
    session: AsyncSession,
    *,
    status: str | None,
    region: str | None,
    business_date: dt.date | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    filters = []
    if status:
        filters.append(Declaration.status == status)
    if region:
        filters.append(Declaration.region_code == region)
    if business_date:
        filters.append(Declaration.business_date == business_date)
    count_stmt = select(func.count()).select_from(Declaration)
    rows_stmt = select(Declaration).order_by(Declaration.id.desc()).limit(limit).offset(offset)
    for condition in filters:
        count_stmt = count_stmt.where(condition)
        rows_stmt = rows_stmt.where(condition)
    total = int((await session.execute(count_stmt)).scalar_one())
    rows = list((await session.execute(rows_stmt)).scalars().all())
    return {
        "items": [DeclarationOut.model_validate(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


async def get_declaration(session: AsyncSession, declaration_no: str) -> DeclarationOut:
    declaration = (
        await session.execute(
            select(Declaration).where(Declaration.declaration_no == declaration_no)
        )
    ).scalar_one_or_none()
    if declaration is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "申报单不存在"})
    return DeclarationOut.model_validate(declaration)


async def process_callback(
    session: AsyncSession, raw_body: bytes, signature: str, now: dt.datetime
) -> CallbackAck:
    now = as_utc(now)
    try:
        raw_json = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_callback_body", "message": "回执报文不是合法 JSON"},
        ) from exc
    try:
        payload = CallbackPayload.model_validate(raw_json)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_callback_body", "message": exc.errors()[0].get("msg", "字段错误")},
        ) from exc
    callback_timestamp = as_utc(payload.timestamp)
    if abs((now - callback_timestamp).total_seconds()) > settings.callback_tolerance_seconds:
        raise HTTPException(
            status_code=401,
            detail={"code": "callback_timestamp_out_of_window", "message": "回执时间戳超出窗口"},
        )

    existing = (
        await session.execute(
            select(CallbackEvent).where(CallbackEvent.event_id == payload.event_id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        declaration = (
            await session.execute(
                select(Declaration).where(Declaration.declaration_no == existing.declaration_no)
            )
        ).scalar_one_or_none()
        if declaration is None:
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "申报单不存在"})
        return CallbackAck(
            event_id=existing.event_id,
            declaration_no=existing.declaration_no,
            applied=existing.applied,
            reason="duplicate_event",
            duplicate=True,
            version=existing.version,
            status=existing.status,  # type: ignore[arg-type]
            declaration_version=declaration.version,
            declaration_status=declaration.status,  # type: ignore[arg-type]
        )

    nonce_exists = (
        await session.execute(
            select(CallbackNonce).where(CallbackNonce.nonce == payload.nonce)
        )
    ).scalar_one_or_none()
    if nonce_exists is not None:
        raise HTTPException(
            status_code=401,
            detail={"code": "callback_nonce_replayed", "message": "回执 nonce 已使用"},
        )

    declaration = (
        await session.execute(
            select(Declaration).where(Declaration.declaration_no == payload.declaration_no)
        )
    ).scalar_one_or_none()
    if declaration is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "申报单不存在"})
    hs = await session.get(HsCode, declaration.hs_code)
    if hs is None:
        raise HTTPException(status_code=422, detail={"code": "unknown_hs_code", "message": "商品编码不存在"})

    # 初始实现：未校验 X-ClearKit-Signature。
    applied = False
    if payload.version < declaration.version:
        outcome = "stale_version"
    elif payload.version == declaration.version:
        outcome = "duplicate_version"
    elif declaration.status in TERMINAL_BASELINE:
        outcome = "terminal_state"
    elif not _transition_allowed(declaration.status, payload.status):
        outcome = "invalid_transition"
    else:
        applied = True
        outcome = "applied"
        declaration.status = payload.status
        declaration.version = payload.version
        declaration.updated_at = now
        expected = calc_tax(declaration.declared_value_cents, hs.tax_rate_bp)
        declaration.expected_tax_cents = expected
        declaration.platform_tax_cents = payload.tax_cents
        declaration.tax_difference_cents = payload.tax_cents - expected
        if payload.status == "inspecting" and payload.supplement_due_at is not None:
            declaration.supplement_due_at = as_utc(payload.supplement_due_at)

    business_date = payload.business_date or callback_timestamp.date()
    event = CallbackEvent(
        event_id=payload.event_id,
        declaration_no=declaration.declaration_no,
        nonce=payload.nonce,
        version=payload.version,
        status=payload.status,
        declared_value_cents=payload.declared_value_cents,
        tax_cents=payload.tax_cents,
        callback_timestamp=callback_timestamp,
        received_at=now,
        business_date=business_date,
        source="callback",
        raw_body=raw_body.decode("utf-8", "replace"),
        signature=signature,
        applied=applied,
        outcome=outcome,
        supplement_due_at=as_utc(payload.supplement_due_at) if payload.supplement_due_at else None,
    )
    session.add(event)
    session.add(CallbackNonce(nonce=payload.nonce, event_id=payload.event_id, received_at=now))
    await session.commit()
    return CallbackAck(
        event_id=payload.event_id,
        declaration_no=declaration.declaration_no,
        applied=applied,
        reason=None if applied else outcome,
        duplicate=False,
        version=payload.version,
        status=payload.status,
        declaration_version=declaration.version,
        declaration_status=declaration.status,  # type: ignore[arg-type]
    )


async def get_callback_event(session: AsyncSession, event_id: str) -> CallbackEventOut:
    event = (
        await session.execute(select(CallbackEvent).where(CallbackEvent.event_id == event_id))
    ).scalar_one_or_none()
    if event is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "回执事件不存在"})
    return CallbackEventOut.model_validate(event)


async def sync_declaration(
    session: AsyncSession, declaration_no: str, now: dt.datetime
) -> DeclarationOut:
    now = as_utc(now)
    declaration = (
        await session.execute(
            select(Declaration).where(Declaration.declaration_no == declaration_no)
        )
    ).scalar_one_or_none()
    if declaration is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "申报单不存在"})
    try:
        async with httpx.AsyncClient(
            base_url=settings.platform_url, timeout=settings.platform_timeout_seconds
        ) as client:
            response = await client.get(f"/v1/declarations/{declaration_no}")
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "platform_unavailable", "message": f"清关平台暂不可用：{exc}"},
        ) from exc
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "平台没有该申报单"})
    if response.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail={"code": "platform_unavailable", "message": f"平台返回 {response.status_code}"},
        )
    raw_body = response.text
    data = json.loads(raw_body)
    version = int(data.get("version", 1))
    target_status = str(data.get("status", "submitted"))
    if target_status not in STATUS_VALUES:
        raise HTTPException(
            status_code=502,
            detail={"code": "platform_bad_receipt", "message": "平台回执状态非法"},
        )
    declared_value = int(
        data.get("declared_value_cents", declaration.declared_value_cents)
    )
    tax_cents = int(data.get("tax_cents", declaration.expected_tax_cents))
    business_date = (
        dt.date.fromisoformat(data["business_date"])
        if data.get("business_date")
        else declaration.business_date
    )
    applied = False
    if version < declaration.version:
        outcome = "stale_version"
    elif version == declaration.version:
        outcome = "duplicate_version"
    elif declaration.status in TERMINAL_BASELINE:
        outcome = "terminal_state"
    elif not _transition_allowed(declaration.status, target_status):
        outcome = "invalid_transition"
    else:
        applied = True
        outcome = "applied"
    event_id = f"POLL-{declaration.declaration_no}-V{version}"
    existing = (
        await session.execute(
            select(CallbackEvent).where(CallbackEvent.event_id == event_id)
        )
    ).scalar_one_or_none()
    if existing is None:
        supplement_due_at = (
            as_utc(dt.datetime.fromisoformat(data["supplement_due_at"]))
            if data.get("supplement_due_at")
            else None
        )
        if applied:
            hs = await session.get(HsCode, declaration.hs_code)
            if hs is None:
                raise HTTPException(status_code=422, detail={"code": "unknown_hs_code", "message": "商品编码不存在"})
            declaration.status = target_status
            declaration.version = version
            declaration.updated_at = now
            expected = calc_tax(declaration.declared_value_cents, hs.tax_rate_bp)
            declaration.expected_tax_cents = expected
            declaration.platform_tax_cents = tax_cents
            difference = tax_cents - expected
            declaration.tax_difference_cents = difference
            if difference != 0:
                session.add(
                    TaxDifference(
                        declaration_no=declaration.declaration_no,
                        event_id=event_id,
                        expected_tax_cents=expected,
                        callback_tax_cents=tax_cents,
                        difference_cents=difference,
                        business_date=business_date,
                        created_at=now,
                    )
                )
            if target_status == "inspecting" and supplement_due_at is not None:
                declaration.supplement_due_at = supplement_due_at
        session.add(
            CallbackEvent(
                event_id=event_id,
                declaration_no=declaration.declaration_no,
                nonce=f"POLL-NONCE-{declaration.declaration_no}-{version}",
                version=version,
                status=target_status,
                declared_value_cents=declared_value,
                tax_cents=tax_cents,
                callback_timestamp=now,
                received_at=now,
                business_date=business_date,
                source="poll",
                raw_body=raw_body,
                signature="",
                applied=applied,
                outcome=outcome,
                supplement_due_at=supplement_due_at,
            )
        )
    await session.commit()
    await session.refresh(declaration)
    return DeclarationOut.model_validate(declaration)


async def supplement_declaration(
    session: AsyncSession,
    declaration_no: str,
    payload: SupplementCreate,
    now: dt.datetime,
) -> DeclarationOut:
    now = as_utc(now)
    declaration = (
        await session.execute(
            select(Declaration).where(Declaration.declaration_no == declaration_no)
        )
    ).scalar_one_or_none()
    if declaration is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "申报单不存在"})
    if declaration.status != "inspecting":
        raise HTTPException(
            status_code=409,
            detail={"code": "invalid_state", "message": "只有查验中的申报单可以补资料"},
        )
    documents = [item.strip() for item in payload.documents if item.strip()]
    missing = [name for name in settings.required_documents if name not in documents]
    if missing:
        raise HTTPException(
            status_code=422,
            detail={"code": "missing_documents", "message": "缺少补件：" + "、".join(missing)},
        )
    session.add(
        SupplementRecord(
            declaration_no=declaration.declaration_no,
            version=declaration.version,
            documents=documents,
            note=payload.note,
            created_at=now,
        )
    )
    declaration.status = "submitted"
    declaration.updated_at = now
    await session.commit()
    await session.refresh(declaration)
    return DeclarationOut.model_validate(declaration)


async def expire_supplements(session: AsyncSession, now: dt.datetime) -> dict[str, Any]:
    now = as_utc(now)
    rows = list(
        (
            await session.execute(
                select(Declaration).where(
                    Declaration.status == "inspecting",
                    Declaration.supplement_due_at.is_not(None),
                    Declaration.supplement_due_at <= now,
                )
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        row.status = "rejected"
        row.version += 1
        row.updated_at = now
    await session.commit()
    return {"expired": len(rows), "declaration_nos": [row.declaration_no for row in rows]}


async def reconcile(session: AsyncSession, business_date: dt.date) -> ReconciliationReport:
    declarations = list(
        (
            await session.execute(
                select(Declaration)
                .where(Declaration.business_date == business_date, Declaration.status != "draft")
                .order_by(Declaration.declaration_no)
            )
        )
        .scalars()
        .all()
    )
    by_no = {item.declaration_no: item for item in declarations}
    events = list(
        (
            await session.execute(
                select(CallbackEvent)
                .where(
                    CallbackEvent.declaration_no.in_(by_no.keys()),
                    CallbackEvent.business_date == business_date,
                )
                .order_by(CallbackEvent.version, CallbackEvent.id)
            )
        )
        .scalars()
        .all()
    )
    latest: dict[str, CallbackEvent] = {}
    for event in events:
        latest[event.declaration_no] = event

    missing_items: list[ReconciliationItem] = []
    amount_items: list[ReconciliationItem] = []
    status_items: list[ReconciliationItem] = []
    for declaration in declarations:
        event = latest.get(declaration.declaration_no)
        if event is None:
            missing_items.append(
                ReconciliationItem(
                    declaration_no=declaration.declaration_no,
                    submission_no=declaration.submission_no,
                    order_no=declaration.order_no,
                    declared_value_cents=declaration.declared_value_cents,
                    latest_callback_value_cents=None,
                    latest_callback_status=None,
                    declaration_status=declaration.status,
                    latest_callback_version=None,
                )
            )
            continue
        item = ReconciliationItem(
            declaration_no=declaration.declaration_no,
            submission_no=declaration.submission_no,
            order_no=declaration.order_no,
            declared_value_cents=declaration.declared_value_cents,
            latest_callback_value_cents=event.declared_value_cents,
            latest_callback_status=event.status,
            declaration_status=declaration.status,
            latest_callback_version=event.version,
        )
        if event.declared_value_cents != declaration.declared_value_cents:
            amount_items.append(item)
        if event.status != declaration.status:
            status_items.append(item)
    counts = {
        "missing_receipt": len(missing_items),
        "amount_difference": len(amount_items),
        "status_difference": len(status_items),
    }
    return ReconciliationReport(
        business_date=business_date,
        counts=counts,
        items={
            "missing_receipt": missing_items,
            "amount_difference": amount_items,
            "status_difference": status_items,
        },
    )


async def list_tax_differences(
    session: AsyncSession, declaration_no: str | None
) -> list[TaxDifferenceOut]:
    stmt = select(TaxDifference).order_by(TaxDifference.id.desc())
    if declaration_no:
        stmt = stmt.where(TaxDifference.declaration_no == declaration_no)
    rows = list((await session.execute(stmt)).scalars().all())
    return [TaxDifferenceOut.model_validate(row) for row in rows]
