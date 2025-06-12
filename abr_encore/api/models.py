from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ReplayModeEnum(str, Enum):
    NEXT = "next"
    TIME = "time"


class TraceFileInfo(BaseModel):
    file_path: str
    stream_type: str = Field(..., description="Either 'hls' or 'dash'")
    manifest_url: Optional[str] = None
    entries_count: int = 0
    manifest_count: int = 0
    segment_count: int = 0


class StreamStatus(BaseModel):
    trace_file: str
    stream_type: str = Field(..., description="Either 'hls' or 'dash'")
    mode: ReplayModeEnum
    current_manifest: Optional[str] = None
    started_at: Optional[str] = None
    is_active: bool = False
