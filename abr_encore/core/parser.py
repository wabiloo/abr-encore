import base64
import json
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from .models import HarEntry, HarFile, StreamType


class HarParser:
    def __init__(self, har_path: str):
        """Initialize the HAR parser with the path to the HAR file.

        Args:
            har_path: Path to the HAR file
        """
        self.har_path = har_path
        self.har_data: Optional[HarFile] = None
        self.entries: List[HarEntry] = []
        self.stream_type: StreamType = StreamType()
        self._load_har_file()
        self._detect_stream_type()

    def _load_har_file(self) -> None:
        """Load the HAR file and parse it into a structured object."""
        with open(self.har_path, "r", encoding="utf-8") as f:
            har_json = json.load(f)
            self.har_data = HarFile.model_validate(har_json)
            self.entries = self.har_data.log.entries

    def _detect_stream_type(self) -> None:
        """Detect the type of stream (HLS or DASH) and its first manifest."""
        for entry in self.entries:
            url = entry.request.url
            content_type = self._get_content_type(entry)

            # Check for HLS manifest
            if url.endswith(".m3u8") or content_type in [
                "application/x-mpegurl",
                "application/vnd.apple.mpegurl",
            ]:
                self.stream_type.is_hls = True
                self.stream_type.manifest_url = url
                self.stream_type.first_timestamp = entry.startedDateTime
                return

            # Check for DASH manifest
            elif url.endswith(".mpd") or content_type == "application/dash+xml":
                self.stream_type.is_dash = True
                self.stream_type.manifest_url = url
                self.stream_type.first_timestamp = entry.startedDateTime
                return

    def _get_content_type(self, entry: HarEntry) -> Optional[str]:
        """Get the content type from the response headers."""
        for header in entry.response.headers:
            if header.name.lower() == "content-type":
                return header.value.lower()
        return None

    def get_manifest_urls(self) -> Dict[str, List[str]]:
        """Get all unique manifest URLs."""
        hls_urls = set()
        dash_urls = set()
        for entry in self.entries:
            url = entry.request.url
            content_type = self._get_content_type(entry)

            # skip HEAD and OPTIONS requests
            if entry.request.method != "GET":
                continue

            if url.endswith(".m3u8") or content_type in [
                "application/x-mpegurl",
                "application/vnd.apple.mpegurl",
            ]:
                hls_urls.add(url)

            if url.endswith(".mpd") or content_type == "application/dash+xml":
                dash_urls.add(url)

        return {"hls": list(hls_urls), "dash": list(dash_urls)}

    def get_manifest_entries(self) -> List[HarEntry]:
        """Get all entries related to manifest files."""
        manifest_entries = []

        for entry in self.entries:
            url = entry.request.url
            content_type = self._get_content_type(entry)

            # skip HEAD and OPTIONS requests
            if entry.request.method != "GET":
                continue

            if self.stream_type.is_hls:
                if url.endswith(".m3u8") or content_type in [
                    "application/x-mpegurl",
                    "application/vnd.apple.mpegurl",
                ]:
                    manifest_entries.append(entry)
            elif self.stream_type.is_dash:
                if url.endswith(".mpd") or content_type == "application/dash+xml":
                    manifest_entries.append(entry)

        return manifest_entries

    def get_segment_entries(self) -> List[HarEntry]:
        """Get all entries related to media segments."""
        segment_entries = []

        for entry in self.entries:
            url = entry.request.url
            content_type = self._get_content_type(entry)

            if self.stream_type.is_hls:
                if url.endswith(".ts") or content_type in [
                    "video/mp2t",
                    "audio/mp2t",
                    "video/mp4",
                    "audio/mp4",
                ]:
                    segment_entries.append(entry)
            elif self.stream_type.is_dash:
                if (
                    url.endswith(".m4s")
                    or url.endswith(".mp4")
                    or content_type in ["video/mp4", "audio/mp4"]
                ):
                    segment_entries.append(entry)

        return segment_entries

    def get_entry_by_url(self, url: str) -> Optional[HarEntry]:
        """Find an entry by its URL."""
        for entry in self.entries:
            if entry.request.url == url:
                return entry
        return None

    def get_entry_by_relative_time(self, relative_time_ms: float) -> Optional[HarEntry]:
        """Get the entry closest to the relative time (from the first manifest)."""
        if not self.stream_type.first_timestamp:
            return None

        manifest_entries = self.get_manifest_entries()
        if not manifest_entries:
            return None

        # Sort entries by time
        sorted_entries = sorted(manifest_entries, key=lambda e: e.startedDateTime)

        # Find the closest entry to the requested time
        for entry in sorted_entries:
            entry_time_delta = (
                entry.startedDateTime - self.stream_type.first_timestamp
            ).total_seconds() * 1000
            if entry_time_delta >= relative_time_ms:
                return entry

        # If we get here, return the last entry
        return sorted_entries[-1] if sorted_entries else None

    def get_next_manifest_after(self, reference_entry: HarEntry) -> Optional[HarEntry]:
        """Get the next manifest entry after the reference entry."""
        manifest_entries = self.get_manifest_entries()
        if not manifest_entries:
            return None

        # Sort entries by time
        sorted_entries = sorted(manifest_entries, key=lambda e: e.startedDateTime)

        # Find the reference entry and return the next one
        for i, entry in enumerate(sorted_entries):
            if (
                entry.request.url == reference_entry.request.url
                and i < len(sorted_entries) - 1
            ):
                return sorted_entries[i + 1]

        return None

    def decode_response_content(self, entry: HarEntry) -> Optional[str]:
        """Decode the response content from the entry."""
        if not entry.response.content.text:
            return None

        content = entry.response.content.text

        # Check if content is encoded
        if (
            entry.response.content.encoding
            and entry.response.content.encoding.lower() == "base64"
        ):
            try:
                content = base64.b64decode(content).decode("utf-8")
            except Exception:
                return content

        return content
