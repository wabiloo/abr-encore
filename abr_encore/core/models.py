from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class HarCookie(BaseModel):
    name: str
    value: str
    path: Optional[str] = None
    domain: Optional[str] = None
    expires: Optional[datetime] = None
    httpOnly: Optional[bool] = None
    secure: Optional[bool] = None


class HarHeader(BaseModel):
    name: str
    value: str


class HarQueryString(BaseModel):
    name: str
    value: str


class HarPostData(BaseModel):
    mimeType: str
    text: Optional[str] = None
    params: Optional[List[Dict[str, Any]]] = None


class HarRequest(BaseModel):
    method: str
    url: str
    httpVersion: str
    cookies: List[HarCookie] = Field(default_factory=list)
    headers: List[HarHeader] = Field(default_factory=list)
    queryString: List[HarQueryString] = Field(default_factory=list)
    postData: Optional[HarPostData] = None
    headersSize: int = -1
    bodySize: int = -1


class HarContent(BaseModel):
    size: int
    mimeType: str
    text: Optional[str] = None
    encoding: Optional[str] = None


class HarResponse(BaseModel):
    status: int
    statusText: str
    httpVersion: str
    cookies: List[HarCookie] = Field(default_factory=list)
    headers: List[HarHeader] = Field(default_factory=list)
    content: HarContent
    redirectURL: str = ""
    headersSize: int = -1
    bodySize: int = -1


class HarEntry(BaseModel):
    startedDateTime: datetime
    time: float
    id: str = Field(alias="_id")
    request: HarRequest
    response: HarResponse
    cache: Dict[str, Any] = Field(default_factory=dict)
    timings: Dict[str, Any] = Field(default_factory=dict)
    serverIPAddress: Optional[str] = None
    connection: Optional[str] = None


class HarLog(BaseModel):
    version: str
    creator: Dict[str, Any]
    browser: Optional[Dict[str, Any]] = None
    pages: Optional[List[Dict[str, Any]]] = None
    entries: List[HarEntry]


class HarFile(BaseModel):
    log: HarLog


class StreamType(BaseModel):
    is_hls: bool = False
    is_dash: bool = False
    manifest_url: Optional[str] = None
    first_timestamp: Optional[datetime] = None
