import base64
import json
from typing import Dict, List, Optional

from loguru import logger

from .models import HarEntry, HarFile


class HarHandler:
    """
    This class is responsible for handling the HAR file, parsing it
    and tracking a series of related manifest entries
    """

    def __init__(self, har_path: str):
        """Initialize the HAR parser with the path to the HAR file.

        Args:
            har_path: Path to the HAR file
        """
        self.har_path = har_path
        self.har_data: Optional[HarFile] = None
        self.entries: List[HarEntry] = []
        self.manifest_url_tracked: Optional[str] = None
        self._load_har_file()

        self._preselect_manifest_url()

    def _load_har_file(self) -> None:
        """Load the HAR file and parse it into a structured object."""
        with open(self.har_path, "r", encoding="utf-8") as f:
            har_json = json.load(f)

            # we rely on Pydantic to validate and parse the HAR file
            self.har_data = HarFile.model_validate(har_json)
            self.entries = self.har_data.log.entries

    def detect_manifest_urls(self) -> Dict[str, List[str]]:
        """Get all unique manifest URLs."""
        hls_urls = set()
        dash_urls = set()
        for entry in self.entries:
            url = entry.request.url

            # skip unusable entries
            if not self._is_usable(entry):
                continue

            # detect HLS
            if self._is_hls(entry):
                hls_urls.add(url)

            # detect DASH
            if self._is_dash(entry):
                dash_urls.add(url)

        return {"dash": list(dash_urls), "hls": list(hls_urls)}

    def get_first_entry_by_url(self, url: str) -> Optional[HarEntry]:
        """Find the first entry by its URL."""
        for entry in self.entries:
            if not self._is_usable(entry):
                continue

            if entry.request.url == url:
                return entry
        raise ValueError(f"No entry found for URL: {url}")

    # === MANIFEST TRACKING ===
    # Methods to track entries related to manifest files

    def track_manifest_url(self, url: str) -> None:
        """Track the manifest URL."""
        self.manifest_url_tracked = url
        return True

    def _preselect_manifest_url(self) -> None:
        """Preselect the manifest URL based on the HAR file."""
        candidate_urls = self.detect_manifest_urls()

        if len(candidate_urls["dash"]) + len(candidate_urls["hls"]) > 1:
            logger.warning(
                "Multiple manifest URLs found, using the first one: {}".format(
                    candidate_urls["dash"][0]
                    if candidate_urls["dash"]
                    else candidate_urls["hls"][0]
                )
            )

        # Select the first candidate url
        if candidate_urls["dash"]:
            self.track_manifest_url(candidate_urls["dash"][0])
        elif candidate_urls["hls"]:
            self.track_manifest_url(candidate_urls["hls"][0])

        return

    def get_tracked_manifest_entries(self) -> List[HarEntry]:
        """Get all entries related to manifest files."""
        manifest_entries = []

        if not self.manifest_url_tracked:
            raise ValueError(
                "No manifest URL tracked. Use _preselect_manifest_url() first."
            )

        for entry in self.entries:
            url = entry.request.url

            # skip unusable entries
            if not self._is_usable(entry):
                continue

            if url == self.manifest_url_tracked:
                manifest_entries.append(entry)

        return manifest_entries

    def get_stream_type(self) -> str:
        """Get the stream type."""
        if not self.manifest_url_tracked:
            raise ValueError(
                "No manifest URL tracked. Use _preselect_manifest_url() first."
            )

        if self._is_hls(self.get_tracked_manifest_entries()[0]):
            return "hls"
        elif self._is_dash(self.get_tracked_manifest_entries()[0]):
            return "dash"
        else:
            raise ValueError("Stream type not recognized")

    # === SEGMENT EXTRACTION ===
    # Methods to extract media segments from the HAR file

    def get_segment_entries(self) -> List[HarEntry]:
        """Get all entries related to media segments."""
        segment_entries = []

        for entry in self.entries:
            url = entry.request.url
            content_type = self._get_content_type(entry)

            if self.get_stream_type() == "hls":
                if url.endswith(".ts") or content_type in [
                    "video/mp2t",
                    "audio/mp2t",
                    "video/mp4",
                    "audio/mp4",
                ]:
                    segment_entries.append(entry)
            elif self.get_stream_type() == "dash":
                if (
                    url.endswith(".m4s")
                    or url.endswith(".mp4")
                    or content_type in ["video/mp4", "audio/mp4"]
                ):
                    segment_entries.append(entry)

        return segment_entries

    # def get_entry_by_relative_time(self, relative_time_ms: float) -> Optional[HarEntry]:
    #     """Get the entry closest to the relative time (from the first manifest)."""
    #     if not self.stream_type.first_timestamp:
    #         return None

    #     manifest_entries = self.get_manifest_entries()
    #     if not manifest_entries:
    #         return None

    #     # Sort entries by time
    #     sorted_entries = sorted(manifest_entries, key=lambda e: e.startedDateTime)

    #     # Find the closest entry to the requested time
    #     for entry in sorted_entries:
    #         entry_time_delta = (
    #             entry.startedDateTime - self.stream_type.first_timestamp
    #         ).total_seconds() * 1000
    #         if entry_time_delta >= relative_time_ms:
    #             return entry

    #     # If we get here, return the last entry
    #     return sorted_entries[-1] if sorted_entries else None

    # def get_next_manifest_after(self, reference_entry: HarEntry) -> Optional[HarEntry]:
    #     """Get the next manifest entry after the reference entry."""
    #     manifest_entries = self.get_manifest_entries()
    #     if not manifest_entries:
    #         return None

    #     # Sort entries by time
    #     sorted_entries = sorted(manifest_entries, key=lambda e: e.startedDateTime)

    #     # Find the reference entry and return the next one
    #     for i, entry in enumerate(sorted_entries):
    #         if (
    #             entry.request.url == reference_entry.request.url
    #             and i < len(sorted_entries) - 1
    #         ):
    #             return sorted_entries[i + 1]

    #     return None

    # === HELPER METHODS ===

    @staticmethod
    def decode_response_content(entry: HarEntry) -> Optional[str]:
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

    @staticmethod
    def _is_usable(entry: HarEntry) -> bool:
        """Check if the entry is usable."""
        if entry.request.method != "GET":
            return False
        if entry.response.status != 200:
            return False

        if entry.response.content.text is None:
            return False

        return True

    @staticmethod
    def _get_content_type(entry: HarEntry) -> Optional[str]:
        """Get the content type from the response headers."""
        for header in entry.response.headers:
            if header.name.lower() == "content-type":
                return header.value.lower()
        return None

    @staticmethod
    def _is_dash(entry: HarEntry) -> bool:
        """Check if the entry is a DASH entry."""
        return (
            entry.request.url.endswith(".mpd")
            or HarHandler._get_content_type(entry) == "application/dash+xml"
        )

    @staticmethod
    def _is_hls(entry: HarEntry) -> bool:
        """Check if the entry is a HLS entry."""
        return entry.request.url.endswith(".m3u8") or HarHandler._get_content_type(
            entry
        ) in [
            "application/x-mpegurl",
            "application/vnd.apple.mpegurl",
        ]
