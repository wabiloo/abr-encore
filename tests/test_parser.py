import json
import os
import tempfile
import unittest
from datetime import datetime

from abr_encore.core.archive import HarHandler
from abr_encore.core.models import (
    HarContent,
    HarEntry,
    HarFile,
    HarLog,
    HarRequest,
    HarResponse,
)


class TestHarParser(unittest.TestCase):
    def setUp(self):
        """Create a temporary HAR file for testing."""
        # Create a sample HAR file structure
        har_data = {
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
                                {
                                    "name": "Content-Type",
                                    "value": "application/x-mpegurl",
                                }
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
                            "headers": [
                                {"name": "Content-Type", "value": "video/mp2t"}
                            ],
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

        # Create a temporary file
        self.temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".har")
        with open(self.temp_file.name, "w") as f:
            json.dump(har_data, f)

        self.parser = HarHandler(self.temp_file.name)

    def tearDown(self):
        """Clean up temporary files."""
        os.unlink(self.temp_file.name)

    def test_har_loading(self):
        """Test loading the HAR file."""
        self.assertIsNotNone(self.parser.har_data)
        self.assertEqual(len(self.parser.entries), 2)

    def test_stream_type_detection(self):
        """Test stream type detection."""
        self.assertTrue(self.parser.stream_type.is_hls)
        self.assertFalse(self.parser.stream_type.is_dash)
        self.assertEqual(
            self.parser.stream_type.manifest_url, "https://example.com/stream.m3u8"
        )

    def test_get_manifest_entries(self):
        """Test getting manifest entries."""
        manifests = self.parser.get_tracked_manifest_entries()
        self.assertEqual(len(manifests), 1)
        self.assertEqual(manifests[0].request.url, "https://example.com/stream.m3u8")

    def test_get_segment_entries(self):
        """Test getting segment entries."""
        segments = self.parser.get_segment_entries()
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0].request.url, "https://example.com/segment1.ts")

    def test_get_entry_by_url(self):
        """Test getting an entry by URL."""
        entry = self.parser.get_first_entry_by_url("https://example.com/stream.m3u8")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.request.url, "https://example.com/stream.m3u8")

    def test_decode_response_content(self):
        """Test decoding response content."""
        manifest_entry = self.parser.get_first_entry_by_url(
            "https://example.com/stream.m3u8"
        )
        content = self.parser.decode_response_content(manifest_entry)
        self.assertIn("#EXTM3U", content)
        self.assertIn("segment1.ts", content)


if __name__ == "__main__":
    unittest.main()
