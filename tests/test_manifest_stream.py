from datetime import datetime, timedelta, timezone

import pytest
import yarl
from trace_shrink.manifest_stream import ManifestStream


# Minimal test classes to simulate TraceEntry and sub-objects
class TestTimeline:
    def __init__(self, request_start):
        self.request_start = request_start


class TestRequest:
    def __init__(self, url):
        self.url = url


class TestResponse:
    def __init__(self, headers):
        self.headers = headers


class TestTraceEntry:
    def __init__(self, timestamp):
        self.timeline = TestTimeline(timestamp)
        self.request = TestRequest(
            yarl.URL(f"https://example.com/manifest_{timestamp:%H%M%S}.m3u8")
        )
        self.response = TestResponse({"content-type": "application/vnd.apple.mpegurl"})
        self.id = f"entry_{timestamp.isoformat()}"


# Helper to create mock TraceEntry objects with specific timestamps
def create_mock_entry(timestamp: datetime):
    return TestTraceEntry(timestamp)
