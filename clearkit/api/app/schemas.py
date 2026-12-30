from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Status = Literal["draft", "submitted", "inspecting", "released", "rejected", "returned"]


class RegionOut(BaseModel):
    code: str
    name: str
    max_declared_value_cents: int


class HsCodeOut(BaseModel):
    code: str
    name: str
    tax_rate_bp: int
    restricted_regions: list[str]


class DeclarationCreate(BaseModel):
    submission_no: str = Field(min_length=1, max_length=64)
    order_no: str = Field(min_length=1, max_length=64)
    destination_region_code: str = Field(min_length=1, max_length=24)
    hs_code: str = Field(min_length=1, max_length=32)
    declared_value_cents: int = Field(gt=0, le=10**13)
    business_date: dt.date | None = None
    submit: bool = True

    @field_validator("submission_no", "order_no", "destination_region_code", "hs_code")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("不能为空白")
        return value


class DeclarationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    declaration_no: str
    submission_no: str
    order_no: str
    batch_id: int
    region_code: str
    hs_code: str
    business_date: dt.date
    piece_no: int
    piece_count: int
    declared_value_cents: int
    status: Status
    version: int
    receipt_no: str | None
    expected_tax_cents: int
    platform_tax_cents: int | None
    tax_difference_cents: int
    supplement_due_at: dt.datetime | None
    created_at: dt.datetime
    updated_at: dt.datetime


class BatchOut(BaseModel):
    submission_no: str
    receipt_no: str | None
    piece_count: int
    status: Status
    idempotent_replay: bool
    declarations: list[DeclarationOut]


class TaxQuoteIn(BaseModel):
    hs_code: str = Field(min_length=1, max_length=32)
    declared_value_cents: int = Field(gt=0, le=10**13)


class TaxQuoteOut(BaseModel):
    hs_code: str
    declared_value_cents: int
    tax_rate_bp: int
    tax_cents: int


class SupplementCreate(BaseModel):
    documents: list[str] = Field(default_factory=list, max_length=20)
    note: str | None = Field(default=None, max_length=500)


class ExpireRequest(BaseModel):
    now: dt.datetime | None = None


class CallbackPayload(BaseModel):
    event_id: str = Field(min_length=4, max_length=128)
    declaration_no: str = Field(min_length=1, max_length=128)
    version: int = Field(ge=1)
    status: Status
    declared_value_cents: int = Field(gt=0, le=10**13)
    tax_cents: int = Field(ge=0, le=10**13)
    timestamp: dt.datetime
    nonce: str = Field(min_length=8, max_length=128)
    business_date: dt.date | None = None
    supplement_due_at: dt.datetime | None = None


class CallbackAck(BaseModel):
    event_id: str
    declaration_no: str
    accepted: bool = True
    applied: bool
    reason: str | None = None
    duplicate: bool = False
    version: int
    status: Status
    declaration_version: int
    declaration_status: Status


class CallbackEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    declaration_no: str
    nonce: str
    version: int
    status: Status
    declared_value_cents: int
    tax_cents: int
    callback_timestamp: dt.datetime
    received_at: dt.datetime
    business_date: dt.date
    source: str
    raw_body: str
    signature: str
    applied: bool
    outcome: str
    supplement_due_at: dt.datetime | None


class ReconciliationItem(BaseModel):
    declaration_no: str
    submission_no: str
    order_no: str
    declared_value_cents: int
    latest_callback_value_cents: int | None
    latest_callback_status: str | None
    declaration_status: str
    latest_callback_version: int | None


class ReconciliationReport(BaseModel):
    business_date: dt.date
    counts: dict[str, int]
    items: dict[str, list[ReconciliationItem]]


class TaxDifferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    declaration_no: str
    event_id: str | None
    expected_tax_cents: int
    callback_tax_cents: int
    difference_cents: int
    business_date: dt.date
    created_at: dt.datetime
