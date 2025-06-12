import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import main
from abr_encore.api.app import create_app


class TestCLI(unittest.TestCase):
    def setUp(self):
        """Create a temporary HAR file for testing."""
        # Create minimal sample HAR file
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
                                "text": "#EXTM3U\n#EXT-X-VERSION:3\n",
                            },
                            "redirectURL": "",
                            "headersSize": -1,
                            "bodySize": -1,
                        },
                        "cache": {},
                        "timings": {"wait": 100},
                    }
                ],
            }
        }

        # Create a temporary file
        self.temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".har")
        with open(self.temp_file.name, "w") as f:
            json.dump(har_data, f)

    def tearDown(self):
        """Clean up temporary files."""
        os.unlink(self.temp_file.name)

    @patch("argparse.ArgumentParser.parse_args")
    @patch("abr_encore.api.app.run_server")
    def test_cli_arguments(self, mock_run_server, mock_parse_args):
        """Test that CLI arguments are correctly passed to run_server."""
        # Mock the parsed arguments
        args = MagicMock()
        args.har_file = self.temp_file.name
        args.port = 8080
        args.host = "127.0.0.1"
        args.mode = "next"
        mock_parse_args.return_value = args

        # Run the CLI
        main.main()

        # Check that run_server was called with the correct arguments
        mock_run_server.assert_called_once_with(
            self.temp_file.name, "127.0.0.1", 8080, "next"
        )

    def test_create_app(self):
        """Test that the create_app function creates a FastAPI app."""
        app = create_app(self.temp_file.name)
        self.assertEqual(app.title, "ABR Encore")
        self.assertTrue(callable(app))


if __name__ == "__main__":
    unittest.main()
