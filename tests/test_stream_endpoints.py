import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from abr_encore.api.app import create_app


class TestStreamEndpoints(unittest.TestCase):
    def setUp(self):
        """Create a temporary HAR file for testing."""
        # Create minimal sample HLS HAR file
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
                            "headers": [],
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
                                "text": "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nsegment1.ts",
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
                            "url": "https://example.com/stream.m3u8",
                            "httpVersion": "HTTP/1.1",
                            "headers": [],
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
                                "text": "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nsegment2.ts",
                            },
                            "redirectURL": "",
                            "headersSize": -1,
                            "bodySize": -1,
                        },
                        "cache": {},
                        "timings": {"wait": 100},
                    },
                    {
                        "startedDateTime": "2023-01-01T00:00:00.000Z",
                        "time": 100,
                        "request": {
                            "method": "GET",
                            "url": "https://example.com/manifest.mpd",
                            "httpVersion": "HTTP/1.1",
                            "headers": [],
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
                                    "value": "application/dash+xml",
                                }
                            ],
                            "content": {
                                "size": 100,
                                "mimeType": "application/dash+xml",
                                "text": "<MPD><Period><AdaptationSet></AdaptationSet></Period></MPD>",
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

        # Create the test client
        self.app = create_app(self.temp_file.name)
        self.client = TestClient(self.app)

    def tearDown(self):
        """Clean up temporary files."""
        os.unlink(self.temp_file.name)

    def test_get_hls_manifest(self):
        """Test getting an HLS manifest."""
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)
        self.assertIn("#EXTM3U", response.text)
        self.assertIn("segment1.ts", response.text)

        # Get the next manifest
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)
        self.assertIn("#EXTM3U", response.text)
        self.assertIn("segment2.ts", response.text)

    @unittest.skip("DASH test not supported by test data yet")
    def test_get_dash_manifest(self):
        """Test getting a DASH manifest."""
        response = self.client.get("/stream.mpd")
        self.assertEqual(response.status_code, 200)
        self.assertIn("<MPD>", response.text)

    def test_restart_stream(self):
        """Test restarting the stream."""
        # First get the initial manifest
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)
        self.assertIn("segment1.ts", response.text)

        # Get the next manifest
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)
        self.assertIn("segment2.ts", response.text)

        # Restart the stream
        response = self.client.post("/api/restart")
        self.assertEqual(response.status_code, 200)

        # Get the manifest again, should be the first one
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)
        self.assertIn("segment1.ts", response.text)

    def test_change_mode(self):
        """Test changing the replay mode."""
        response = self.client.post("/api/mode/next")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mode"], "next")

    def test_jump_to_entry_with_iso_time(self):
        """Test jumping to an entry with ISO8601 datetime."""
        # First get the initial manifest
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)

        # Jump to a specific time (the second entry in our test data)
        response = self.client.post(
            "/api/goto", params={"time": "2023-01-01T00:00:10.000Z"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Stream jumped to time", response.json()["status"])

        # Get the manifest, should be the second one
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)
        self.assertIn("segment2.ts", response.text)

        # Test with an invalid time format
        response = self.client.post("/api/goto", params={"time": "invalid-time-format"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Invalid datetime format", response.json()["detail"])

    def test_jump_to_entry_with_rfc2822_time(self):
        """Test jumping to an entry with RFC 2822 datetime format."""
        # First restart the stream and get the initial manifest
        response = self.client.post("/api/restart")
        self.assertEqual(response.status_code, 200)

        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)

        # Jump to a specific time using RFC 2822 format (should match the second entry)
        response = self.client.post(
            "/api/goto", params={"time": "Mon, 01 Jan 2023 00:00:10 GMT"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Stream jumped to time", response.json()["status"])

        # Get the manifest, should be the second one
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)
        self.assertIn("segment2.ts", response.text)

    def test_jump_to_entry_with_simple_time(self):
        """Test jumping to an entry with simple time format (HH:MM:SS)."""
        # First restart the stream and get the initial manifest
        response = self.client.post("/api/restart")
        self.assertEqual(response.status_code, 200)

        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)

        # Jump to a specific time using simple time format (should match the second entry)
        # The second entry in our test data has startedDateTime "2023-01-01T00:00:10.000Z"
        response = self.client.post("/api/goto", params={"time": "00:00:10"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Stream jumped to time", response.json()["status"])

        # Get the manifest, should be the second one
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)
        self.assertIn("segment2.ts", response.text)

        # Test with milliseconds
        response = self.client.post("/api/restart")
        self.assertEqual(response.status_code, 200)

        response = self.client.post("/api/goto", params={"time": "00:00:10.000"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Stream jumped to time", response.json()["status"])

        # Get the manifest, should be the second one
        response = self.client.get("/stream.m3u8")
        self.assertEqual(response.status_code, 200)
        self.assertIn("segment2.ts", response.text)

        # Test with an invalid time format
        response = self.client.post("/api/goto", params={"time": "25:70:99"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Invalid datetime format", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
