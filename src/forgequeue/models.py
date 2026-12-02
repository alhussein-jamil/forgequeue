"""Queue domain models and API request schemas."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class WebLogHandler(logging.Handler):
    """Captures logs into a bounded ring buffer for WebSocket broadcast."""

    def __init__(self, buf: deque[dict[str, str]]) -> None:
        super().__init__()
        self._buf = buf

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._buf.append(
                {
                    "ts": datetime.fromtimestamp(record.created).strftime("%H:%M:%S"),
                    "level": record.levelname,
                    "msg": record.getMessage(),
                }
            )
        except Exception:  # noqa: BLE001
            pass


@dataclass
class QueueItem:
    id: str
    filename: str
    filepath: str
    repeat_count: int = 1
    completed_copies: int = 0
    submitted_by: str = "User"
    status: str = "queued"
    total_commands: int = 0
    total_layers: int = 0
    filament_mm: float = 0.0
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))


@dataclass
class QueueOptions:
    auto_push: bool = True
    recalibrate_g29: bool = False
    pause_after_job: bool = False


class QueueFileRequest(BaseModel):
    filename: str
    repeat_count: int = 1
    submitted_by: str = "User"


class GcodeRequest(BaseModel):
    command: str


class JogRequest(BaseModel):
    axis: str
    delta: float
    feed: int = 1800


class SweepSettingsRequest(BaseModel):
    eject_temp: Optional[float] = None
    sweep_z: Optional[float] = None


class OptionsRequest(BaseModel):
    auto_push: Optional[bool] = None
    recalibrate_g29: Optional[bool] = None
    pause_after_job: Optional[bool] = None


class TuneRequest(BaseModel):
    speed_pct: Optional[int] = None
    flow_pct: Optional[int] = None
    fan_pct: Optional[int] = None
    hotend_target: Optional[float] = None
    bed_target: Optional[float] = None
    babystep_z: Optional[float] = None
    linear_advance_k: Optional[float] = None


class PaperStepRequest(BaseModel):
    delta: float


class QtyRequest(BaseModel):
    delta: int


class ReorderRequest(BaseModel):
    order: list[str]
