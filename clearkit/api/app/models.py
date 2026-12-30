"""ClearKit 数据模型。所有时间列存 UTC；业务日期单独存 Date。"""
from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import JSON, BigInteger, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Region(Base):
    __tablename__ = "regions"

    code: Mapped[str] = mapped_column(String(24), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    max_declared_value_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)


class HsCode(Base):
    __tablename__ = "hs_codes"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    tax_rate_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    restricted_regions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)


class SubmissionBatch(Base):
    __tablename__ = "submission_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    submission_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    order_no: Mapped[str] = mapped_column(String(64), nullable=False)
    region_code: Mapped[str] = mapped_column(String(24), nullable=False)
    hs_code: Mapped[str] = mapped_column(String(32), nullable=False)
    total_value_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    business_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    receipt_no: Mapped[str | None] = mapped_column(String(128), nullable=True)
    piece_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    declarations: Mapped[list["Declaration"]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="Declaration.piece_no",
    )


class Declaration(Base):
    __tablename__ = "declarations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    declaration_no: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    submission_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    order_no: Mapped[str] = mapped_column(String(64), nullable=False)
    batch_id: Mapped[int] = mapped_column(ForeignKey("submission_batches.id"), nullable=False, index=True)
    region_code: Mapped[str] = mapped_column(ForeignKey("regions.code"), nullable=False)
    hs_code: Mapped[str] = mapped_column(ForeignKey("hs_codes.code"), nullable=False)
    business_date: Mapped[dt.date] = mapped_column(Date, nullable=False, index=True)
    piece_no: Mapped[int] = mapped_column(Integer, nullable=False)
    piece_count: Mapped[int] = mapped_column(Integer, nullable=False)
    declared_value_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    receipt_no: Mapped[str | None] = mapped_column(String(128), nullable=True)
    expected_tax_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    platform_tax_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tax_difference_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    supplement_due_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    batch: Mapped[SubmissionBatch] = relationship(back_populates="declarations")


class CallbackEvent(Base):
    __tablename__ = "callback_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    declaration_no: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    nonce: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    declared_value_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tax_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    callback_timestamp: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    business_date: Mapped[dt.date] = mapped_column(Date, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="callback")
    raw_body: Mapped[str] = mapped_column(Text, nullable=False)
    signature: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    applied: Mapped[bool] = mapped_column(nullable=False, default=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    supplement_due_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CallbackNonce(Base):
    __tablename__ = "callback_nonces"

    nonce: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    received_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TaxDifference(Base):
    __tablename__ = "tax_differences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    declaration_no: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    expected_tax_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    callback_tax_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    difference_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    business_date: Mapped[dt.date] = mapped_column(Date, nullable=False, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SupplementRecord(Base):
    __tablename__ = "supplement_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    declaration_no: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    documents: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PlatformCircuit(Base):
    __tablename__ = "platform_circuit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    opened_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
