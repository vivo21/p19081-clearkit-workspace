"""可拨时钟：沙箱请求可通过 X-ClearKit-Now 指定逻辑 UTC 时间。"""
from __future__ import annotations

import datetime as dt

from fastapi import HTTPException, Request


def parse_instant(value: str) -> dt.datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("时间必须是 ISO-8601 格式") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def logical_now(request: Request | None = None) -> dt.datetime:
    if request is not None:
        raw = request.headers.get("X-ClearKit-Now")
        if raw:
            try:
                return parse_instant(raw)
            except ValueError as exc:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "invalid_clock", "message": str(exc)},
                ) from exc
    return dt.datetime.now(dt.timezone.utc)
