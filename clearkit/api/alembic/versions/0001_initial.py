"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-30
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "regions",
        sa.Column("code", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("max_declared_value_cents", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_table(
        "hs_codes",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("tax_rate_bp", sa.Integer(), nullable=False),
        sa.Column("restricted_regions", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_table(
        "submission_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("submission_no", sa.String(length=64), nullable=False),
        sa.Column("order_no", sa.String(length=64), nullable=False),
        sa.Column("region_code", sa.String(length=24), nullable=False),
        sa.Column("hs_code", sa.String(length=32), nullable=False),
        sa.Column("total_value_cents", sa.BigInteger(), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("receipt_no", sa.String(length=128), nullable=True),
        sa.Column("piece_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_submission_batches_submission_no", "submission_batches", ["submission_no"])
    op.create_table(
        "declarations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("declaration_no", sa.String(length=128), nullable=False),
        sa.Column("submission_no", sa.String(length=64), nullable=False),
        sa.Column("order_no", sa.String(length=64), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("region_code", sa.String(length=24), nullable=False),
        sa.Column("hs_code", sa.String(length=32), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("piece_no", sa.Integer(), nullable=False),
        sa.Column("piece_count", sa.Integer(), nullable=False),
        sa.Column("declared_value_cents", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("receipt_no", sa.String(length=128), nullable=True),
        sa.Column("expected_tax_cents", sa.BigInteger(), nullable=False),
        sa.Column("platform_tax_cents", sa.BigInteger(), nullable=True),
        sa.Column("tax_difference_cents", sa.BigInteger(), nullable=False),
        sa.Column("supplement_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["submission_batches.id"]),
        sa.ForeignKeyConstraint(["hs_code"], ["hs_codes.code"]),
        sa.ForeignKeyConstraint(["region_code"], ["regions.code"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("declaration_no"),
    )
    op.create_index("ix_declarations_business_date", "declarations", ["business_date"])
    op.create_index("ix_declarations_declaration_no", "declarations", ["declaration_no"])
    op.create_index("ix_declarations_batch_id", "declarations", ["batch_id"])
    op.create_index("ix_declarations_status", "declarations", ["status"])
    op.create_index("ix_declarations_submission_no", "declarations", ["submission_no"])
    op.create_table(
        "callback_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("declaration_no", sa.String(length=128), nullable=False),
        sa.Column("nonce", sa.String(length=128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("declared_value_cents", sa.BigInteger(), nullable=False),
        sa.Column("tax_cents", sa.BigInteger(), nullable=False),
        sa.Column("callback_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("raw_body", sa.Text(), nullable=False),
        sa.Column("signature", sa.String(length=256), nullable=False),
        sa.Column("applied", sa.Boolean(), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("supplement_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id"),
    )
    op.create_index("ix_callback_events_event_id", "callback_events", ["event_id"])
    op.create_index("ix_callback_events_declaration_no", "callback_events", ["declaration_no"])
    op.create_index("ix_callback_events_business_date", "callback_events", ["business_date"])
    op.create_table(
        "callback_nonces",
        sa.Column("nonce", sa.String(length=128), nullable=False),
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("nonce"),
    )
    op.create_table(
        "tax_differences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("declaration_no", sa.String(length=128), nullable=False),
        sa.Column("event_id", sa.String(length=128), nullable=True),
        sa.Column("expected_tax_cents", sa.BigInteger(), nullable=False),
        sa.Column("callback_tax_cents", sa.BigInteger(), nullable=False),
        sa.Column("difference_cents", sa.BigInteger(), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tax_differences_declaration_no", "tax_differences", ["declaration_no"])
    op.create_index("ix_tax_differences_business_date", "tax_differences", ["business_date"])
    op.create_table(
        "supplement_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("declaration_no", sa.String(length=128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("documents", sa.JSON(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_supplement_records_declaration_no", "supplement_records", ["declaration_no"])
    op.create_table(
        "platform_circuit",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("platform_circuit")
    op.drop_table("supplement_records")
    op.drop_table("tax_differences")
    op.drop_table("callback_nonces")
    op.drop_table("callback_events")
    op.drop_table("declarations")
    op.drop_table("submission_batches")
    op.drop_table("hs_codes")
    op.drop_table("regions")
