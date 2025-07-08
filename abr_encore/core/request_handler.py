from datetime import datetime, timezone
from typing import Any, Dict, Optional

import yarl
from fastapi import HTTPException, Request, Response
from loguru import logger
from trace_shrink import ArchiveReader, TraceEntry, open_archive
from trace_shrink.formats import MimeType

from abr_encore.core.exceptions import NoManifestEntriesFound, StreamEndReached

from .replay import StreamReplay


class RequestHandler:
    """Layer that bridges between FastAPI and the replay engine."""

    def __init__(self, trace_file_path: str):
        """Initialize the stream handler.

        Args:
            trace_file_path: Path to the trace file
        """
        self.archive_reader: ArchiveReader = open_archive(trace_file_path)
        # Pick the first manifest URL by default (user can override later)
        manifest_urls = self.archive_reader.get_abr_manifest_urls()
        if not manifest_urls:
            raise ValueError("No manifest URLs found in trace file.")
        # TODO - check if multiple manifests are there, and if so, allow the user to select which one to use

        # choose the one with the largest number of manifest entries
        max_entries = 0
        best_manifest_url = None
        for i, manifest_url in enumerate(manifest_urls):
            entries = self.archive_reader.get_entries_for_url(manifest_url.url)
            entry_count = len(entries)
            print(f"  Manifest {i}: {entry_count} entries")

            if entry_count > max_entries:
                max_entries = entry_count
                best_manifest_url = manifest_url.url

        self.manifest_url = str(best_manifest_url)
        self.stream_replay = StreamReplay(self.archive_reader, self.manifest_url)
        self.trace_file_path = trace_file_path

    def set_replay_mode(self, mode: str) -> None:
        """Set the replay mode.

        Args:
            mode: The replay mode (next or time)
        """
        try:
            self.stream_replay.set_mode(mode)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    def restart(self) -> None:
        """Reset the stream to its initial state."""
        self.stream_replay.reset()

    # === Manual cursor movements ===

    async def move_cursor_to_entry_with_id(self, id: str) -> int:
        """Jump to an entry by its ID.

        Args:
            id: The ID of the entry

        Returns:
            The manifest index jumped to
        """
        manifest_index = self.find_manifest_entry_index_by_id(id)
        if manifest_index is None:
            raise HTTPException(
                status_code=404,
                detail=f"Entry with id {id} not found in manifest entries",
            )
        self.stream_replay.set_cursor(manifest_index)
        return manifest_index

    async def move_cursor_forward(self, plus: int) -> int:
        """Jump to an entry a given number of entries forward.

        Args:
            plus: The number of entries to jump forward
        """
        new_index = self.stream_replay.move_cursor_forward(plus)
        return new_index

    async def move_cursor_to_index(self, index: int) -> int:
        """Jump to an entry by its archive index.

        Args:
            index: The index of the entry in the archive

        Returns:
            The manifest index jumped to
        """
        if index < 0 or index >= len(self.archive_reader.entries):
            raise HTTPException(
                status_code=404,
                detail=f"Entry index {index} out of range, this archive has {len(self.archive_reader.entries)} entries",
            )
        self.stream_replay.set_cursor(index)
        return index

    async def move_cursor_to_time(self, time_str: str) -> int:
        """Jump to an entry closest to the specified datetime.

        Args:
            time_str: Datetime string in one of the following formats:
                     - ISO8601 format (e.g., "2023-01-01T12:00:00.000Z")
                     - RFC 2822 format (e.g., "Tue, 08 Apr 2025 18:52:05 GMT")
                     - Simple time format (e.g., "18:52:05" or "18:52:05.671") - assumes UTC time regardless of date

        Returns:
            The index jumped to
        """
        import email.utils
        import re

        # Try ISO8601
        try:
            target_datetime = datetime.fromisoformat(time_str.replace("Z", "+00:00"))
            if target_datetime.tzinfo is None:
                target_datetime = target_datetime.replace(tzinfo=timezone.utc)
        except ValueError:
            # Try RFC 2822
            parsed_tuple = email.utils.parsedate_tz(time_str)
            if parsed_tuple is not None:
                target_datetime = datetime.fromtimestamp(
                    email.utils.mktime_tz(parsed_tuple), tz=timezone.utc
                )
            else:
                # Try simple time (HH:MM:SS[.ms])
                time_match = re.match(
                    r"^(\d{1,2}):(\d{1,2})(?::(\d{1,2})(?:\.(\d{1,3}))?)?$", time_str
                )
                if time_match:
                    hour = int(time_match.group(1))
                    minute = int(time_match.group(2))
                    second = int(time_match.group(3) or 0)
                    millisecond = int(time_match.group(4) or 0)
                    # Use today's date in UTC
                    now = datetime.now(timezone.utc)
                    target_datetime = now.replace(
                        hour=hour,
                        minute=minute,
                        second=second,
                        microsecond=millisecond * 1000,
                        tzinfo=timezone.utc,
                    )
                else:
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid datetime format. Expected ISO8601, RFC 2822, or simple time (HH:MM:SS[.ms])",
                    )

        return self.stream_replay.move_cursor_to_time(target_datetime)

    # === Request handling ===

    # TODO - This seems to replicate quite a lot of the logic of the others
    async def handle_generic_request(self, request: Request) -> Response:
        """Handle an incoming request.

        Args:
            request: The FastAPI request object

        Returns:
            HTTP response
        """
        # TODO - We need to reconstruct the URL to find in the HAR file
        # This is because we're getting requests like http://localhost:8050/some/path
        # but the HAR file has URLs like https://original.site.com/some/path
        # TODO - handle relative URLs to manifest (eg /stream.mpd) when the original URL was longer

        # Get the full request path
        request_path = request.url.path

        # First we check if the path is the same as the manifest path
        if request_path == self.stream_replay.manifest_stream.get_original_path():
            return await self.get_next_manifest()

        # otherwise we check if there are any entries with a matching path
        matching_entries = self.archive_reader.get_entries_by_path(request_path)
        if matching_entries:
            # return the first entry
            entry = matching_entries[0]
            return Response(
                content=entry.content,
                headers=entry.response.headers,
                status_code=entry.response.status_code,
            )

        raise HTTPException(
            status_code=404,
            detail=f"No matching entry found for path: {request_path}",
        )

    async def get_next_manifest(self) -> Response:
        """Get the next manifest as a response.

        Returns:
            HTTP response with the manifest content
        """
        try:
            # If this is the first call, initialize the stream
            if not self.stream_replay.has_started:
                # Initialize the stream
                content, headers = self.stream_replay.get_initial_manifest()
            else:
                # Get the next manifest based on the current mode
                request_time = datetime.now(timezone.utc)
                content, headers = self.stream_replay.get_next_manifest(request_time)
        except StreamEndReached:
            logger.error("Request for manifest after stream has ended")
            raise HTTPException(status_code=410, detail="Stream has ended")
        except NoManifestEntriesFound:
            raise HTTPException(status_code=404, detail="No manifest entries found")
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

        # Remove Content-Encoding header since content is not compressed
        headers_copy = dict(headers)
        headers_copy.pop("Content-Encoding", None)

        # Create response
        response = Response(content=content, headers=headers_copy)

        # Log the manifest index
        logger.info(
            f"Returned manifest index {headers['X-Encore-Manifest-Index']}: id={headers['X-Encore-ID']} | time={headers['X-Encore-Original-Time']}"
        )
        return response

    # === Stream info ===

    def get_stream_info(self) -> Dict[str, Any]:
        """Get information about the stream.

        Returns:
            Dictionary with stream information
        """
        manifest_entries = self.stream_replay.manifest_stream.entries
        segment_entries = [
            e for e in self.archive_reader.entries if e not in manifest_entries
        ]
        stream_type = self.stream_replay.manifest_stream.format
        return {
            "file_path": self.trace_file_path,
            "stream_type": stream_type.value.lower() if stream_type else "unknown",
            "manifest_url": self.manifest_url,
            "entries_count": len(self.archive_reader.entries),
            "manifest_count": len(manifest_entries),
            "segment_count": len(segment_entries),
        }

    def get_stream_status(self) -> Dict[str, Any]:
        """Get the current status of the stream replay.

        Returns:
            Dictionary with stream status
        """
        current_manifest_url = None

        manifest_entries = self.stream_replay.manifest_stream.entries
        if manifest_entries and self.stream_replay.cursor < len(manifest_entries):
            current_manifest_url = manifest_entries[
                self.stream_replay.cursor
            ].request.url

        return {
            "har_file": self.trace_file_path,
            "stream_type": self.archive_reader.get_stream_type(),
            "mode": self.stream_replay.mode,
            "current_manifest": current_manifest_url,
            "started_at": (
                self.stream_replay.replay_start_time.isoformat()
                if self.stream_replay.replay_start_time
                else None
            ),
            "is_active": self.stream_replay.has_started,
            "manifest_index": self.stream_replay.cursor,
        }

    # TODO - move the logic to the HarHandler class
    def find_entry_index_by_id(self, id: str) -> Optional[int]:
        """Find an entry by its ID in the entire archive.

        Args:
            id: The ID of the entry
        """
        return next(
            (
                index
                for index, entry in enumerate(self.archive_reader.entries)
                if entry.id == id
            ),
            None,
        )

    def find_manifest_entry_index_by_id(self, id: str) -> Optional[int]:
        """Find an entry by its ID within the manifest entries.

        Args:
            id: The ID of the entry

        Returns:
            The index within the manifest entries, or None if not found
        """
        manifest_entries = self.stream_replay.manifest_stream.entries
        return next(
            (index for index, entry in enumerate(manifest_entries) if entry.id == id),
            None,
        )
