from pydantic import BaseModel, Field
from typing import Optional, List, Dict
from enum import Enum


class ReplayModeEnum(str, Enum):
    NEXT = "next"
    TIME = "time"


class HarFileInfo(BaseModel):
    file_path: str
    stream_type: str = Field(..., description="Either 'hls' or 'dash'")
    manifest_url: Optional[str] = None
    entries_count: int = 0
    manifest_count: int = 0
    segment_count: int = 0


class StreamStatus(BaseModel):
    har_file: str
    stream_type: str = Field(..., description="Either 'hls' or 'dash'")
    mode: ReplayModeEnum
    current_manifest: Optional[str] = None
    started_at: Optional[str] = None
    is_active: bool = False 