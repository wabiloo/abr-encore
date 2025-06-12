import mimetypes
from datetime import datetime
from typing import Dict, Optional, Tuple

from loguru import logger

from abr_encore.core.exceptions import NoManifestEntriesFound, StreamEndReached

from ..utils.url_utils import get_path_from_url
from .archive import HarHandler
from .models import HarEntry


class ReplayMode:
    NEXT = "next"
    TIME = "time"


class StreamReplay:
    def __init__(self, archive_handler: HarHandler):
        """Initialize the stream replay with a HAR parser.

        Args:
            archive_handler: The archive handler instance
        """
        self.archive_handler = archive_handler
        self.cursor = 0  # tracks the index of the current tracked manifest entry
        self.replay_start_time: Optional[datetime] = None
        self.mode = ReplayMode.TIME

        # Get all manifest entries and sort by timestamp
        self.manifest_entries = sorted(
            self.archive_handler.get_tracked_manifest_entries(),
            key=lambda e: e.startedDateTime,
        )

    def reset(self):
        """Reset the stream state."""
        self.replay_start_time = datetime.now()
        self.cursor = 0

    def set_mode(self, mode: str) -> None:
        """Set the replay mode.

        Args:
            mode: The replay mode (next or time)
        """
        if mode in [ReplayMode.NEXT, ReplayMode.TIME]:
            self.mode = mode
        else:
            raise ValueError(f"Invalid mode: {mode}. Must be 'next' or 'time'")

    def set_cursor(self, index: int) -> None:
        """Set the cursor to a specific index.

        Args:
            index: The index to set the cursor to
        """
        self.cursor = index
        logger.debug(f"Cursor set to index {index}")

    def move_cursor_forward(self, delta: int) -> int:
        """Move the cursor forward by a given number of entries.

        Args:
            delta: The number of entries to move forward

        Returns:
            The new index
        """
        return self.set_cursor(self.cursor + delta)

    def _get_manifest_content(
        self, index: int
    ) -> Tuple[Optional[str], Dict[str, str], int]:
        """Get manifest content and headers for a specific index.

        Args:
            index: The index of the manifest entry to retrieve

        Returns:
            Tuple of (content, headers, status_code)
        """
        entry = self.manifest_entries[index]
        content = self.archive_handler.decode_response_content(entry)
        headers = self._extract_headers(entry)

        # Add debug headers
        headers["X-Encore-Manifest-Index"] = str(index)
        headers["X-Encore-ID"] = entry.id
        headers["X-Encore-Original-Time"] = entry.startedDateTime.isoformat()

        original_status = entry.response.status

        return content, headers, original_status

    def get_initial_manifest(self) -> Tuple[Optional[str], Dict[str, str]]:
        """Get the initial manifest content and its headers.

        Returns:
            Tuple of (content, headers, status_code)
        """
        if not self.manifest_entries:
            raise NoManifestEntriesFound()

        # Set the start time
        self.reset()

        # Get content and headers from the first manifest entry
        content, headers, _ = self._get_manifest_content(self.cursor)
        return content, headers

    def get_next_manifest(
        self, request_time: datetime
    ) -> Tuple[Optional[str], Dict[str, str]]:
        """Get the next manifest based on the current mode.

        Args:
            request_time: The current request time

        Returns:
            Tuple of (content, headers, status_code)
        """
        if not self.manifest_entries:
            raise NoManifestEntriesFound()

        if self.mode == ReplayMode.NEXT:
            # Check if we've reached the last entry
            if self.cursor >= len(self.manifest_entries) - 1:
                raise StreamEndReached()
            # Move to the next manifest
            next_index = self.cursor + 1
        elif self.mode == ReplayMode.TIME:
            # Find the next manifest based on time delta
            delta_since_first_request_ms = (
                request_time - self.replay_start_time
            ).total_seconds() * 1000

            first_entry_timestamp = self.archive_handler.get_tracked_manifest_entries()[
                0
            ].startedDateTime

            # Find the next manifest that matches our time delta
            selected_entry = None
            for i, entry in enumerate(
                self.manifest_entries[self.cursor :],
                self.cursor,
            ):
                entry_time_delta = (
                    entry.startedDateTime - first_entry_timestamp
                ).total_seconds() * 1000
                if entry_time_delta >= delta_since_first_request_ms:
                    # return as soon as we find a match
                    selected_entry = entry
                    break

            # no entry selected if the time delta between requests is larger than the total duration of the stream
            if selected_entry is None:
                raise StreamEndReached()

            next_index = self.manifest_entries.index(selected_entry)

        # Update the current index
        self.cursor = next_index

        # Get content and headers using the helper method
        content, headers, _ = self._get_manifest_content(next_index)
        return content, headers

    def get_next_response(
        self, request_url: str, request_time: datetime
    ) -> Tuple[Optional[str], Dict[str, str], int]:
        """Get the next response based on the current mode.

        Args:
            request_url: The URL of the current request
            request_time: The time of the current request

        Returns:
            Tuple of (content, headers, status_code)
        """
        entry: Optional[HarEntry] = None

        # Check if this is a manifest request
        is_manifest = self._is_manifest_url(request_url)

        if is_manifest:
            content, headers, status_code = self.get_next_manifest(request_time)
            return content, headers, status_code

        # For non-manifest requests, find a direct match
        entry = self.archive_handler.get_first_entry_by_url(request_url)
        if not entry:
            return None, {}, 404

        # Get content and headers
        content = self.archive_handler.decode_response_content(entry)
        headers = self._extract_headers(entry)

        # Add tracking headers
        headers["X-Encore-ID"] = entry.id
        headers["X-Encore-Entry-Index"] = str(entry.index)
        headers["X-Encore-Original-Time"] = entry.startedDateTime.isoformat()

        return content, headers, 200

    def _is_manifest_url(self, url: str) -> bool:
        """Check if the URL is for a manifest file."""
        path = get_path_from_url(url)
        return (
            path.endswith(".m3u8")
            or path.endswith(".mpd")
            or self._get_content_type_from_url(url)
            in [
                "application/x-mpegurl",
                "application/vnd.apple.mpegurl",
                "application/dash+xml",
            ]
        )

    def _get_content_type_from_url(self, url: str) -> Optional[str]:
        """Guess the content type from the URL."""
        path = get_path_from_url(url)
        content_type, _ = mimetypes.guess_type(path)
        return content_type

    def _extract_headers(self, entry: HarEntry) -> Dict[str, str]:
        """Extract response headers from the entry."""
        headers = {}
        for header in entry.response.headers:
            # Skip certain headers that should be managed by the server
            if header.name.lower() not in ["transfer-encoding", "connection"]:
                headers[header.name] = header.value

        return headers
