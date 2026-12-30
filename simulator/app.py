"""本地回环清关平台模拟器。

支持注入超时、429、5xx、拒收、乱序与重复回执；所有数据只存在进程内存。
"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import hmac
import json
import os
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

app = FastAPI(title="ClearKit 清关平台模拟器", version="1.0.0")

STATE: dict[str, Any] = {
    "mode": "ok",
    "retry_after": 1,
    "delay_ms": 0,
    "script": [],
    "calls": 0,
    "poll_calls": 0,
    "receipts": {},
    "last_requests": [],
    "emit_counter": 0,
}


def reset_state() -> None:
    STATE.update(
        {
            "mode": "ok",
            "retry_after": 1,
            "delay_ms": 0,
            "script": [],
            "calls": 0,
            "poll_calls": 0,
            "receipts": {},
            "last_requests": [],
            "emit_counter": 0,
        }
    )


def next_step() -> dict[str, Any]:
    if STATE["script"]:
        return dict(STATE["script"].pop(0))
    return {
        "mode": STATE["mode"],
        "retry_after": STATE["retry_after"],
        "delay_ms": STATE["delay_ms"],
    }


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "clearkit-simulator"}


@app.post("/__admin/reset")
async def admin_reset() -> dict[str, bool]:
    reset_state()
    return {"ok": True}


@app.post("/__admin/mode")
async def admin_mode(request: Request) -> dict[str, Any]:
    body = await request.json()
    mode = body.get("mode", "ok")
    if mode not in {"ok", "429", "500", "timeout", "reject"}:
        raise HTTPException(status_code=422, detail="unknown mode")
    STATE["mode"] = mode
    STATE["retry_after"] = int(body.get("retry_after", 1))
    STATE["delay_ms"] = int(body.get("delay_ms", 0))
    return {"mode": mode, "retry_after": STATE["retry_after"], "delay_ms": STATE["delay_ms"]}


@app.post("/__admin/script")
async def admin_script(request: Request) -> dict[str, Any]:
    body = await request.json()
    steps = body.get("steps")
    if not isinstance(steps, list):
        raise HTTPException(status_code=422, detail="steps must be list")
    for step in steps:
        if step.get("mode") not in {"ok", "429", "500", "timeout", "reject"}:
            raise HTTPException(status_code=422, detail="unknown step mode")
    STATE["script"] = [dict(step) for step in steps]
    return {"remaining": len(STATE["script"])}


@app.get("/__admin/stats")
async def admin_stats() -> dict[str, Any]:
    return {
        "mode": STATE["mode"],
        "retry_after": STATE["retry_after"],
        "delay_ms": STATE["delay_ms"],
        "calls": STATE["calls"],
        "poll_calls": STATE["poll_calls"],
        "script_remaining": len(STATE["script"]),
        "receipts": STATE["receipts"],
        "last_requests": STATE["last_requests"][-5:],
    }


@app.post("/__admin/receipts/{declaration_no}")
async def admin_receipt(declaration_no: str, request: Request) -> dict[str, Any]:
    body = await request.json()
    receipt = STATE["receipts"].get(declaration_no)
    if receipt is None:
        raise HTTPException(status_code=404, detail="declaration not found")
    for key in (
        "status",
        "version",
        "declared_value_cents",
        "tax_cents",
        "business_date",
        "supplement_due_at",
    ):
        if key in body:
            receipt[key] = body[key]
    return receipt


@app.post("/v1/declarations")
async def submit_declaration(request: Request) -> JSONResponse:
    STATE["calls"] += 1
    body = await request.json()
    STATE["last_requests"].append(body)
    step = next_step()
    mode = step.get("mode", "ok")
    if mode == "429":
        return JSONResponse(
            status_code=429,
            content={"code": "rate_limited", "message": "synthetic 429"},
            headers={"Retry-After": str(step.get("retry_after", STATE["retry_after"]))},
        )
    if mode == "500":
        return JSONResponse(
            status_code=500,
            content={"code": "platform_internal_error", "message": "synthetic 500"},
        )
    if mode == "reject":
        return JSONResponse(
            status_code=422,
            content={"accepted": False, "rejection_reason": "synthetic_rejection"},
        )
    if mode == "timeout":
        await asyncio.sleep(max(0.0, float(step.get("delay_ms", STATE["delay_ms"])) / 1000.0))

    submission_no = str(body.get("submission_no", ""))
    pieces = body.get("pieces", [])
    digest = hashlib.sha1(submission_no.encode("utf-8")).hexdigest()[:12].upper()
    batch_receipt = f"CLR-REC-{digest}"
    out_pieces = []
    for index, piece in enumerate(pieces, start=1):
        declaration_no = piece["declaration_no"]
        piece_no = int(piece.get("piece_no", index))
        receipt_no = f"{batch_receipt}-{piece_no:02d}"
        STATE["receipts"][declaration_no] = {
            "declaration_no": declaration_no,
            "receipt_no": receipt_no,
            "status": "submitted",
            "version": 1,
            "declared_value_cents": int(piece.get("amount_cents", 0)),
            "tax_cents": int(piece.get("tax_cents", 0)),
            "business_date": body.get("business_date"),
            "submission_no": submission_no,
            "piece_no": piece_no,
            "supplement_due_at": None,
        }
        out_pieces.append(
            {
                "declaration_no": declaration_no,
                "receipt_no": receipt_no,
                "version": 1,
                "status": "submitted",
            }
        )
    return JSONResponse(
        status_code=200,
        content={"accepted": True, "receipt_no": batch_receipt, "pieces": out_pieces},
    )


@app.get("/v1/declarations/{declaration_no}")
async def get_declaration(declaration_no: str) -> dict[str, Any]:
    STATE["poll_calls"] += 1
    receipt = STATE["receipts"].get(declaration_no)
    if receipt is None:
        raise HTTPException(status_code=404, detail="declaration not found")
    return receipt


def _callback_secret() -> str:
    return os.environ.get("CLEARKIT_CALLBACK_SECRET", "clearkit-sandbox-secret")


@app.post("/__admin/emit")
async def admin_emit(request: Request) -> dict[str, Any]:
    """向 ClearKit 回调入口发送签名回执；可注入乱序、重复和拒收状态。"""
    body = await request.json()
    events = list(body.get("events", []))
    if body.get("out_of_order"):
        events.reverse()
    for event in events:
        STATE["emit_counter"] += 1
        counter = STATE["emit_counter"]
        event.setdefault("event_id", f"SIM-EVT-{counter:05d}")
        event.setdefault("nonce", f"SIM-NONCE-{counter:05d}")
    if body.get("duplicate"):
        events = [item for event in events for item in (dict(event), dict(event))]
    target = (
        body.get("target_url")
        or os.environ.get("CLEARKIT_CALLBACK_URL")
        or "http://127.0.0.1:8227/api/v1/callbacks/customs"
    )
    results = []
    async with httpx.AsyncClient(timeout=10) as client:
        for event in events:
            now = dt.datetime.now(dt.timezone.utc)
            payload = {
                "event_id": event["event_id"],
                "declaration_no": event["declaration_no"],
                "version": int(event["version"]),
                "status": event["status"],
                "declared_value_cents": int(event.get("declared_value_cents", 0)),
                "tax_cents": int(event.get("tax_cents", 0)),
                "timestamp": event.get("timestamp") or now.isoformat(),
                "nonce": event["nonce"],
                "business_date": event.get("business_date"),
                "supplement_due_at": event.get("supplement_due_at"),
            }
            payload = {key: value for key, value in payload.items() if value is not None}
            raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            signature = "sha256=" + hmac.new(
                _callback_secret().encode("utf-8"), raw.encode("utf-8"), hashlib.sha256
            ).hexdigest()
            response = await client.post(
                target,
                content=raw.encode("utf-8"),
                headers={"Content-Type": "application/json", "X-ClearKit-Signature": signature},
            )
            results.append({"event_id": payload["event_id"], "http_status": response.status_code})
    return {"sent": len(results), "results": results}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("CLEARKIT_SIM_PORT", "8228")))
