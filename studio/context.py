"""Konteks bersama untuk satu run: settings, DB, logger, event, biaya."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, field
from typing import Any

import structlog

from .config import SECRET_ENV_KEYS, Settings, secret
from .db import DB


class BudgetExceeded(RuntimeError):
    pass


def _redact_secrets(_, __, event_dict: dict) -> dict:
    """Pastikan nilai API key tidak pernah muncul di log."""
    values = [v for k in SECRET_ENV_KEYS if (v := secret(k)) and len(v) >= 8]
    if not values:
        return event_dict
    for k, v in list(event_dict.items()):
        if isinstance(v, str):
            for s in values:
                if s in v:
                    v = v.replace(s, "***")
            event_dict[k] = v
    return event_dict


def configure_logging(json_logs: bool = False, level: int = logging.INFO) -> None:
    renderer = structlog.processors.JSONRenderer() if json_logs else structlog.dev.ConsoleRenderer()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            _redact_secrets,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
    )


@dataclass
class Context:
    settings: Settings
    db: DB
    job_id: str | None = None
    stage: str | None = None
    log: Any = field(default_factory=lambda: structlog.get_logger("studio"))

    @classmethod
    def create(cls, settings: Settings) -> "Context":
        return cls(settings=settings, db=DB(settings.db_path))

    def for_stage(self, job_id: str, stage: str) -> "Context":
        return Context(self.settings, self.db, job_id, stage,
                       structlog.get_logger("studio").bind(job=job_id, stage=stage))

    # --- event bus: pipeline hanya memancarkan event; dashboard menerjemahkannya ---
    def emit(self, type_: str, **data: Any) -> None:
        self.db.add_event(type_, self.job_id, self.stage, data)
        self.log.info(type_, **{k: v for k, v in data.items() if k != "preview"})

    def progress(self, pct: float, message: str = "") -> None:
        self.emit("job_progress", pct=round(pct, 1), message=message)

    # --- biaya ---------------------------------------------------------
    def check_budget(self) -> None:
        spent = self.db.spent_today()
        limit = self.settings.budget.daily_usd
        if spent >= limit:
            raise BudgetExceeded(f"Anggaran harian habis: ${spent:.2f} dari ${limit:.2f}")

    def record_cost(self, *, provider: str, model: str, input_tokens: int = 0,
                    output_tokens: int = 0, units: float = 0.0, usd: float | None = None) -> float:
        if usd is None:
            p = self.settings.llm.pricing.get(model)
            usd = 0.0 if p is None else (input_tokens * p.input + output_tokens * p.output) / 1_000_000
        self.db.add_cost(job_id=self.job_id, stage=self.stage, provider=provider, model=model,
                         input_tokens=input_tokens, output_tokens=output_tokens, units=units, usd=usd)
        self.log.info("cost", provider=provider, model=model, input_tokens=input_tokens,
                      output_tokens=output_tokens, usd=round(usd, 5))
        return usd
