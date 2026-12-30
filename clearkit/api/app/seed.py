"""确定性合成数据：6 关区、200 编码、1500 申报单、4000 回执。SEED=20261227。"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import sys

from sqlalchemy import text

from app.db import SessionLocal, engine
from app.models import (
    CallbackEvent,
    CallbackNonce,
    Declaration,
    HsCode,
    PlatformCircuit,
    Region,
    SubmissionBatch,
)
from app.services.core import calc_tax

SEED = 20261227
BASE_DATE = dt.date(2026, 12, 1)
PUBLIC_REGIONS: tuple[tuple[str, str, int], ...] = (
    ("NORTH", "北岭关区", 5_000_000),
    ("EAST", "东澜关区", 6_000_000),
    ("SOUTH", "南屿关区", 7_000_000),
    ("WEST", "西岚关区", 8_000_000),
    ("CENTRAL", "中州关区", 4_000_000),
    ("HARBOR", "海门关区", 9_000_000),
)
TAX_RATES_BP: tuple[int, ...] = (0, 300, 500, 700, 900, 1300, 1600, 2000)


def meta_rows() -> tuple[list[Region], list[HsCode]]:
    regions = [
        Region(code=code, name=name, max_declared_value_cents=limit)
        for code, name, limit in PUBLIC_REGIONS
    ]
    hs_rows: list[HsCode] = []
    for index in range(200):
        blocked = PUBLIC_REGIONS[index % len(PUBLIC_REGIONS)][0]
        hs_rows.append(
            HsCode(
                code=f"HS-{index + 1:04d}",
                name=f"合成商品{index + 1:04d}",
                tax_rate_bp=TAX_RATES_BP[index % len(TAX_RATES_BP)],
                restricted_regions=[blocked],
            )
        )
    return regions, hs_rows


async def _truncate() -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE callback_nonces, callback_events, tax_differences, "
                "supplement_records, declarations, submission_batches, platform_circuit, "
                "hs_codes, regions RESTART IDENTITY CASCADE"
            )
        )


def _status_for(index: int) -> str:
    if index % 23 == 0:
        return "returned"
    if index % 20 == 0:
        return "rejected"
    if index % 5 == 0:
        return "inspecting"
    return "released"


async def seed_clear(seed: int = SEED, reset: bool = True) -> dict[str, int]:
    """按固定种子重建合成数据。seed 参数参与确定性值计算。"""
    if reset:
        await _truncate()
    regions, hs_rows = meta_rows()
    base_dt = dt.datetime(2026, 12, 1, 8, 0, tzinfo=dt.timezone.utc)
    async with SessionLocal() as session:
        session.add_all(regions)
        session.add_all(hs_rows)
        session.add(PlatformCircuit(id=1, consecutive_failures=0, opened_at=None, updated_at=base_dt))
        await session.flush()

        callbacks: list[CallbackEvent] = []
        nonces: list[CallbackNonce] = []
        cb_counter = 0
        for index in range(1500):
            i = index + 1
            business_date = BASE_DATE + dt.timedelta(days=index % 29)
            hs_index = index % 200
            blocked = PUBLIC_REGIONS[hs_index % len(PUBLIC_REGIONS)][0]
            allowed_region = PUBLIC_REGIONS[(hs_index + 1 + (index // 200)) % len(PUBLIC_REGIONS)][0]
            if allowed_region == blocked:
                allowed_region = PUBLIC_REGIONS[(hs_index + 2) % len(PUBLIC_REGIONS)][0]
            hs = hs_rows[hs_index]
            value = 100_000 + ((index * 7919 + seed) % 3_700_001)
            final_status = _status_for(index)
            versions = [2, 3, 4] if index < 1000 else [2, 3]
            final_version = versions[-1]
            created = base_dt.replace(day=1) + dt.timedelta(days=index % 29, hours=(index % 7) + 1)
            batch = SubmissionBatch(
                submission_no=f"SEED-SUB-{i:06d}",
                order_no=f"SEED-ORD-{((index * 37) % 997) + 1:06d}",
                region_code=allowed_region,
                hs_code=hs.code,
                total_value_cents=value,
                business_date=business_date,
                request_fingerprint=f"seed-{seed}-{index:06d}",
                receipt_no=f"SEED-REC-{i:06d}",
                piece_count=1,
                status="submitted",
                created_at=created,
                updated_at=created,
            )
            session.add(batch)
            await session.flush()
            declaration = Declaration(
                declaration_no=f"CLR-SEED-{i:06d}",
                submission_no=batch.submission_no,
                order_no=batch.order_no,
                batch_id=batch.id,
                region_code=allowed_region,
                hs_code=hs.code,
                business_date=business_date,
                piece_no=1,
                piece_count=1,
                declared_value_cents=value,
                status=final_status,
                version=final_version,
                receipt_no=f"SEED-REC-{i:06d}-01",
                expected_tax_cents=calc_tax(value, hs.tax_rate_bp),
                platform_tax_cents=calc_tax(value, hs.tax_rate_bp)
                + (137 if index % 31 == 0 else 0),
                tax_difference_cents=137 if index % 31 == 0 else 0,
                supplement_due_at=(created + dt.timedelta(hours=24))
                if final_status == "inspecting"
                else None,
                created_at=created,
                updated_at=created,
            )
            session.add(declaration)
            for seq, version in enumerate(versions, start=1):
                if version == final_version:
                    status_name = final_status
                else:
                    status_name = "inspecting"
                ts = created + dt.timedelta(minutes=seq * 17)
                raw = {
                    "event_id": f"SEED-CB-{cb_counter + 1:06d}",
                    "declaration_no": declaration.declaration_no,
                    "version": version,
                    "status": status_name,
                    "declared_value_cents": value,
                    "tax_cents": calc_tax(value, hs.tax_rate_bp),
                    "timestamp": ts.isoformat(),
                    "nonce": f"SEED-NONCE-{cb_counter + 1:06d}",
                    "business_date": business_date.isoformat(),
                }
                if final_status == "inspecting" and version == final_version:
                    raw["supplement_due_at"] = (ts + dt.timedelta(hours=24)).isoformat()
                callbacks.append(
                    CallbackEvent(
                        event_id=raw["event_id"],
                        declaration_no=declaration.declaration_no,
                        nonce=raw["nonce"],
                        version=version,
                        status=status_name,
                        declared_value_cents=value,
                        tax_cents=raw["tax_cents"],
                        callback_timestamp=ts,
                        received_at=ts,
                        business_date=business_date,
                        source="callback",
                        raw_body=json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                        signature="seed",
                        applied=True,
                        outcome="applied",
                        supplement_due_at=ts + dt.timedelta(hours=24)
                        if raw.get("supplement_due_at")
                        else None,
                    )
                )
                nonces.append(CallbackNonce(nonce=raw["nonce"], event_id=raw["event_id"], received_at=ts))
                cb_counter += 1
        session.add_all(callbacks)
        session.add_all(nonces)
        await session.commit()
        # 可拨时钟初始行单独校准
        circuit = await session.get(PlatformCircuit, 1)
        if circuit is not None:
            circuit.updated_at = base_dt
            await session.commit()
    result = {
        "seed": seed,
        "regions": len(regions),
        "hs_codes": len(hs_rows),
        "declarations": 1500,
        "callbacks": cb_counter,
    }
    print(json.dumps(result, ensure_ascii=False))
    return result


async def main(argv: list[str]) -> int:
    reset = True
    seed = SEED
    if len(argv) > 1 and argv[1] == "clear":
        reset = True
    if len(argv) > 2:
        seed = int(argv[2])
    await seed_clear(seed=seed, reset=reset)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv)))
