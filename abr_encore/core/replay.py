import mimetypes
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

from loguru import logger
from trace_shrink import ArchiveReader, ManifestStream, TraceEntry

from abr_encore.core.exceptions import NoManifestEntriesFound, StreamEndReached

from ..utils.url_utils import get_path_from_url


class ReplayMode:
    NEXT = "next"
    TIME = "time"


class StreamReplay:
    def __init__(self, archive_reader: ArchiveReader, manifest_url: str):
        """Initialize the stream replay with a trace-shrink reader and manifest URL.

        Args:
            archive_reader: The trace-shrink ArchiveReader instance
            manifest_url: The manifest URL to track
        """
        self.archive_reader = archive_reader
        self.manifest_stream = self.archive_reader.get_manifest_stream(manifest_url)
        self.cursor = 0  # tracks the index of the current tracked manifest entry
        self.replay_start_time: Optional[datetime] = None
        self.mode = ReplayMode.TIME
        self.has_started = False

    def reset(self):
        """Reset the stream state."""
        self.replay_start_time = datetime.now(tz=timezone.utc)
        self.cursor = 0
        self.has_started = False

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
        self.cursor += delta
        return self.cursor

    def _get_manifest_content(
        self, index: int
    ) -> Tuple[Optional[str], Dict[str, str], int]:
        """Get manifest content and headers for a specific index.

        Args:
            index: The index of the manifest entry to retrieve

        Returns:
            Tuple of (content, headers, status_code)
        """
        entry = self.manifest_stream[index]
        content = entry.response.body.text if entry.response.body else None
        headers = self._extract_headers(entry)

        # Add debug headers
        headers["X-Encore-Manifest-Index"] = str(index)
        headers["X-Encore-ID"] = entry.id
        headers["X-Encore-Original-Time"] = entry.timeline.request_start.isoformat()

        original_status = entry.response.status_code

        return content, headers, original_status

    def get_initial_manifest(self) -> Tuple[Optional[str], Dict[str, str]]:
        """Get the initial manifest content and its headers.

        Returns:
            Tuple of (content, headers)
        """
        if not self.manifest_stream:
            raise NoManifestEntriesFound()

        # Set the start time
        self.reset()

        self.has_started = True

        # Get content and headers from the first manifest entry
        content, headers, _ = self._get_manifest_content(self.cursor)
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
        entry: Optional[TraceEntry] = None

        # Check if this is a manifest request
        is_manifest = self._is_manifest_url(request_url)

        if is_manifest:
            content, headers = self.get_next_manifest(request_time)
            return content, headers, 200

        # For non-manifest requests, find a direct match
        entry = next(
            (e for e in self.archive_reader.entries if e.request.url == request_url),
            None,
        )
        if not entry:
            return None, {}, 404

        # Get content and headers
        content = entry.response.body.text if entry.response.body else None
        headers = self._extract_headers(entry)

        # Add tracking headers
        headers["X-Encore-ID"] = entry.id
        headers["X-Encore-Original-Time"] = entry.timeline.request_start.isoformat()

        return content, headers, 200

    def get_next_manifest(
        self, request_time: datetime
    ) -> Tuple[Optional[str], Dict[str, str]]:
        """Get the next manifest based on the current mode.

        Args:
            request_time: The current request time

        Returns:
            Tuple of (content, headers)
        """
        if not self.manifest_stream:
            raise NoManifestEntriesFound()

        if self.mode == ReplayMode.NEXT:
            # Check if we've reached the last entry
            if self.cursor >= len(self.manifest_stream) - 1:
                raise StreamEndReached()
            # Move to the next manifest
            next_index = self.cursor + 1
        elif self.mode == ReplayMode.TIME:
            # Find the next manifest based on time delta
            delta_since_first_request_ms = (
                request_time - self.replay_start_time
            ).total_seconds() * 1000

            first_entry_timestamp = self.manifest_stream[0].timeline.request_start

            # Find the next manifest that matches our time delta
            selected_entry = None
            for i, entry in enumerate(
                self.manifest_stream[self.cursor :],
                self.cursor,
            ):
                entry_time_delta = (
                    entry.timeline.request_start - first_entry_timestamp
                ).total_seconds() * 1000
                if entry_time_delta >= delta_since_first_request_ms:
                    # return as soon as we find a match
                    selected_entry = entry
                    break

            # no entry selected if the time delta between requests is larger than the total duration of the stream
            if selected_entry is None:
                raise StreamEndReached()

            next_index = self.manifest_stream.entries.index(selected_entry)

        # Update the current index
        self.cursor = next_index

        # Get content and headers using the helper method
        content, headers, _ = self._get_manifest_content(next_index)
        return content, headers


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

    def _extract_headers(self, entry: TraceEntry) -> Dict[str, str]:
        """Extract response headers from the entry."""
        return {
            k: v
            for k, v in entry.response.headers.items()
            if k.lower() not in ["transfer-encoding", "connection"]
        }
