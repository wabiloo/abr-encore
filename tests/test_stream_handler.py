import json
import os
import tempfile
from datetime import datetime, timezone

import pytest

from abr_encore.core.request_handler import RequestHandler

# Sample HAR data (copied from test_parser.py)
SAMPLE_HAR = {
    "log": {
        "version": "1.2",
        "creator": {"name": "Test", "version": "1.0"},
        "entries": [
            {
                "startedDateTime": "2023-01-01T00:00:00.000Z",
                "time": 100,
                "request": {
                    "method": "GET",
                    "url": "https://example.com/stream.m3u8",
                    "httpVersion": "HTTP/1.1",
                    "headers": [{"name": "Accept", "value": "*/*"}],
                    "queryString": [],
                    "headersSize": -1,
                    "bodySize": -1,
                },
                "response": {
                    "status": 200,
                    "statusText": "OK",
                    "httpVersion": "HTTP/1.1",
                    "headers": [
                        {"name": "Content-Type", "value": "application/x-mpegurl"}
                    ],
                    "content": {
                        "size": 100,
                        "mimeType": "application/x-mpegurl",
                        "text": "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nsegment1.ts\n#EXTINF:10,\nsegment2.ts",
                    },
                    "redirectURL": "",
                    "headersSize": -1,
                    "bodySize": -1,
                },
                "cache": {},
                "timings": {"wait": 100},
            },
            {
                "startedDateTime": "2023-01-01T00:00:10.000Z",
                "time": 100,
                "request": {
                    "method": "GET",
                    "url": "https://example.com/segment1.ts",
                    "httpVersion": "HTTP/1.1",
                    "headers": [{"name": "Accept", "value": "*/*"}],
                    "queryString": [],
                    "headersSize": -1,
                    "bodySize": -1,
                },
                "response": {
                    "status": 200,
                    "statusText": "OK",
                    "httpVersion": "HTTP/1.1",
                    "headers": [{"name": "Content-Type", "value": "video/mp2t"}],
                    "content": {
                        "size": 1000,
                        "mimeType": "video/mp2t",
                        "text": "binary data would be here",
                        "encoding": "base64",
                    },
                    "redirectURL": "",
                    "headersSize": -1,
                    "bodySize": -1,
                },
                "cache": {},
                "timings": {"wait": 100},
            },
        ],
    }
}


@pytest.fixture
def temp_har_file():
    """Create a temporary HAR file for testing."""
    fd, path = tempfile.mkstemp(suffix=".har")
    with os.fdopen(fd, "w") as f:
        json.dump(SAMPLE_HAR, f)
    yield path
    os.remove(path)


def test_stream_handler_init_and_manifest_detection(temp_har_file):
    handler = RequestHandler(temp_har_file)
    # Should detect the manifest URL
    assert handler.manifest_url == "https://example.com/stream.m3u8"
    # Should have a StreamReplay instance
    assert handler.stream_replay is not None


def test_get_initial_manifest(temp_har_file):
    handler = RequestHandler(temp_har_file)
    content, headers = handler.stream_replay.get_initial_manifest()
    assert "#EXTM3U" in content
    assert "segment1.ts" in content
    assert headers["X-Encore-Manifest-Index"] == "0"
    assert headers["X-Encore-ID"]
    assert headers["X-Encore-Original-Time"]


@pytest.mark.asyncio
async def test_move_cursor_to_time_iso8601(temp_har_file):
    handler = RequestHandler(temp_har_file)
    index = await handler.move_cursor_to_time("2023-01-01T00:00:00.000Z")
    assert index == 0
    index2 = await handler.move_cursor_to_time("2023-01-01T00:00:05.000Z")
    assert index2 == 0
