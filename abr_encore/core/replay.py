import mimetypes
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

from loguru import logger
from trace_shrink import ArchiveReader, ManifestStream, TraceEntry

from abr_encore.core.exceptions import (
    NoManifestEntriesFound,
    NoMatchingManifestEntryFound,
    StreamEndReached,
)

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

    def set_cursor(self, index: int) -> int:
        """Set the cursor to a specific index.

        Args:
            index: The index to set the cursor to
        """
        self.cursor = index
        logger.debug(f"Cursor set to index {index}")

        # reset the replay start time to take into account the jump, as if
        # the stream had started and been played at the original pace
        first_entry = self.manifest_stream[0]
        this_entry = self.manifest_stream[self.cursor]
        stream_time_delta = (
            this_entry.timeline.request_start - first_entry.timeline.request_start
        )
        self.replay_start_time = datetime.now(tz=timezone.utc) - stream_time_delta
        logger.debug(f"Reset replay start time to {self.replay_start_time}")

        return self.cursor

    def move_cursor_forward(self, by: int) -> int:
        """Move the cursor forward by a given number of entries.

        Args:
            delta: The number of entries to move forward

        Returns:
            The new index
        """
        return self.set_cursor(self.cursor + by)

    def move_cursor_to_time(self, target_datetime: datetime) -> int:
        """Move the cursor to the closest entry to the given time.

        Args:
            target_datetime: The target datetime

        Returns:
            The new index
        """

        found_entry = self.manifest_stream.find_entry_by_time(
            target_datetime, tolerance=0, position="nearest"
        )
        if not found_entry:
            raise NoMatchingManifestEntryFound()
        index = self.manifest_stream.entries.index(found_entry)
        return self.set_cursor(index)

    def get_manifest_at_cursor(
        self,
    ) -> Tuple[Optional[str], Dict[str, str], int]:
        """Get manifest content and headers for a specific index.

        Args:
            index: The index of the manifest entry to retrieve

        Returns:
            Tuple of (content, headers, status_code)
        """
        entry = self.manifest_stream[self.cursor]
        headers = self._extract_headers(entry)

        # Add debug headers
        headers["X-Encore-Manifest-Index"] = str(self.cursor)
        headers["X-Encore-ID"] = entry.id
        headers["X-Encore-Original-Time"] = entry.timeline.request_start.isoformat()

        original_status = entry.response.status_code

        return entry.content, headers, original_status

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
        content, headers, _ = self.get_manifest_at_cursor()
        return content, headers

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

        # Then return the manifest at the new cursor
        content, headers, _ = self.get_manifest_at_cursor()
        return content, headers

    def _extract_headers(self, entry: TraceEntry) -> Dict[str, str]:
        """Extract response headers from the entry."""
        return {
            k: v
            for k, v in entry.response.headers.items()
            if k.lower() not in ["transfer-encoding", "connection"]
        }
