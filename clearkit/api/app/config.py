"""ClearKit 运行时配置。

所有密钥只从环境变量读取。仓库里的 sandbox 默认口令仅用于本地回环模拟器，
不是任何外部系统的凭证，部署到真实环境时必须显式覆盖。
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    platform_url: str
    callback_secret: str
    callback_tolerance_seconds: int
    platform_timeout_seconds: float
    circuit_failure_threshold: int
    circuit_open_seconds: int
    required_documents: tuple[str, ...]
    service_version: str = "1.0.0"

    @classmethod
    def from_env(cls) -> "Settings":
        database_url = os.environ.get("CLEARKIT_DATABASE_URL", "").strip()
        if not database_url:
            raise RuntimeError(
                "CLEARKIT_DATABASE_URL 未设置；先运行 scripts/dev_pg.py start，"
                "并导出 .local/pg_dsn.txt 中的 DSN"
            )
        raw_docs = os.environ.get("CLEARKIT_REQUIRED_DOCUMENTS", "invoice,packing_list")
        docs = tuple(item.strip() for item in raw_docs.split(",") if item.strip())
        return cls(
            database_url=database_url,
            platform_url=os.environ.get("CLEARKIT_PLATFORM_URL", "http://127.0.0.1:8228").rstrip("/"),
            callback_secret=os.environ.get("CLEARKIT_CALLBACK_SECRET", "clearkit-sandbox-secret"),
            callback_tolerance_seconds=int(os.environ.get("CLEARKIT_CALLBACK_TOLERANCE_SECONDS", "300")),
            platform_timeout_seconds=float(os.environ.get("CLEARKIT_PLATFORM_TIMEOUT_SECONDS", "5")),
            circuit_failure_threshold=int(os.environ.get("CLEARKIT_CIRCUIT_FAILURES", "5")),
            circuit_open_seconds=int(os.environ.get("CLEARKIT_CIRCUIT_SECONDS", "60")),
            required_documents=docs,
        )


settings = Settings.from_env()
