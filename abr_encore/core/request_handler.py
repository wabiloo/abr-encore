from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import HTTPException, Request, Response
from loguru import logger

from abr_encore.core.exceptions import NoManifestEntriesFound, StreamEndReached

from ..utils.url_utils import get_path_from_url
from .archive import HarHandler
from .replay import StreamReplay


class StreamHandler:
    def __init__(self, har_path: str):
        """Initialize the stream handler.

        Args:
            har_path: Path to the HAR file
        """
        self.archive_handler = HarHandler(har_path)
        self.stream_replay = StreamReplay(self.archive_handler)
        self.har_path = har_path
        self.has_started = False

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
        self.has_started = False

    async def get_next_manifest(self) -> Response:
        """Get the next manifest as a response.

        Returns:
            HTTP response with the manifest content
        """
        try:
            # If this is the first call, initialize the stream
            if not self.has_started:
                # Initialize the stream
                content, headers = self.stream_replay.get_initial_manifest()
                self.has_started = True
            else:
                # Get the next manifest based on the current mode
                request_time = datetime.now()
                content, headers = self.stream_replay.get_next_manifest(request_time)
        except StreamEndReached:
            raise HTTPException(status_code=410, detail="Stream has ended")
        except NoManifestEntriesFound:
            raise HTTPException(status_code=404, detail="No manifest entries found")
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

        # Create response
        response = Response(content=content, headers=headers)

        # Log the manifest index
        logger.info(
            f"Returned manifest index {headers['X-Encore-Manifest-Index']}: id={headers['X-Encore-ID']} | time={headers['X-Encore-Original-Time']}"
        )
        return response

    async def move_cursor_to_entry_with_id(self, id: str) -> int:
        """Jump to an entry by its ID.

        Args:
            id: The ID of the entry

        Returns:
            The index jumped to
        """
        index = self.find_entry_index_by_id(id)
        if index is None:
            raise HTTPException(status_code=404, detail=f"Entry with id {id} not found")
        self.stream_replay.set_cursor(index)
        return index

    async def move_cursor_forward(self, plus: int) -> int:
        """Jump to an entry a given number of entries forward.

        Args:
            plus: The number of entries to jump forward
        """
        new_index = self.stream_replay.move_cursor_forward(plus)
        return new_index

    async def move_cursor_to_index(self, index: int) -> int:
        """Jump to an entry by its index.

        Args:
            index: The index of the entry

        Returns:
            The index jumped to
        """
        if index < 0 or index >= len(self.archive_handler.entries):
            raise HTTPException(
                status_code=404,
                detail=f"Entry index {index} out of range, this archive has {len(self.archive_handler.entries)} entries",
            )
        self.stream_replay.set_cursor(index)
        return index

    # TODO - move the logic to the HarHandler class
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
        try:
            # First try to parse as ISO8601
            try:
                target_datetime = datetime.fromisoformat(
                    time_str.replace("Z", "+00:00")
                )
            except ValueError:
                # If that fails, try parsing as RFC 2822 format
                import email.utils

                parsed_tuple = email.utils.parsedate_tz(time_str)
                if parsed_tuple is not None:
                    target_datetime = datetime.fromtimestamp(
                        email.utils.mktime_tz(parsed_tuple)
                    )
                else:
                    # If that fails too, try parsing as a simple time string (HH:MM:SS[.ms])
                    import re

                    time_match = re.match(
                        r"^(\d{1,2}):(\d{1,2})(?::(\d{1,2})(?:\.(\d{1,3}))?)?$",
                        time_str,
                    )
                    if time_match:
                        hour = int(time_match.group(1))
                        minute = int(time_match.group(2))
                        second = int(time_match.group(3) or 0)
                        # Add millisecond support
                        millisecond = int(time_match.group(4) or 0)

                        if hour > 23 or minute > 59 or second > 59:
                            raise ValueError("Invalid time values")

                        # For time-only strings, we'll search for the time regardless of date
                        # Find all entries with matching time components
                        matching_entries = []
                        for entry in self.archive_handler.entries:
                            entry_time = entry.startedDateTime
                            # Check with millisecond precision if provided
                            if millisecond > 0:
                                entry_ms = entry_time.microsecond // 1000
                                if (
                                    entry_time.hour == hour
                                    and entry_time.minute == minute
                                    and entry_time.second == second
                                    and abs(entry_ms - millisecond) < 10
                                ):  # Small tolerance for ms
                                    matching_entries.append(entry)
                            else:
                                # Without milliseconds, just match hour, minute, second
                                if (
                                    entry_time.hour == hour
                                    and entry_time.minute == minute
                                    and entry_time.second == second
                                ):
                                    matching_entries.append(entry)

                        if matching_entries:
                            # If we found entries with matching time, use the first one
                            closest_entry = matching_entries[0]
                            index = getattr(closest_entry, "index", None)
                            if index is None:
                                index = self.find_entry_index_by_id(closest_entry.id)
                                if index is None:
                                    raise HTTPException(
                                        status_code=404,
                                        detail="Could not determine entry index",
                                    )
                            self.stream_replay.set_cursor(index)
                            return index

                        # If no exact matches, fall back to searching for the closest time
                        # regardless of date (find an entry with closest hour:minute:second.ms)
                        closest_entry = None
                        min_time_diff = float("inf")

                        # Convert to total milliseconds for easier comparison
                        time_ms = (
                            hour * 3600 + minute * 60 + second
                        ) * 1000 + millisecond

                        for entry in self.archive_handler.entries:
                            entry_time = entry.startedDateTime
                            entry_ms = entry_time.microsecond // 1000
                            entry_time_ms = (
                                entry_time.hour * 3600
                                + entry_time.minute * 60
                                + entry_time.second
                            ) * 1000 + entry_ms

                            # Calculate difference, accounting for day wrap-around (24 hours in ms)
                            day_ms = 24 * 60 * 60 * 1000
                            time_diff = min(
                                abs(entry_time_ms - time_ms),
                                day_ms - abs(entry_time_ms - time_ms),
                            )

                            if time_diff < min_time_diff:
                                min_time_diff = time_diff
                                closest_entry = entry

                        if closest_entry:
                            index = getattr(closest_entry, "index", None)
                            if index is None:
                                index = self.find_entry_index_by_id(closest_entry.id)
                                if index is None:
                                    raise HTTPException(
                                        status_code=404,
                                        detail="Could not determine entry index",
                                    )
                            self.stream_replay.set_cursor(index)
                            return index

                    # None of the formats matched
                    raise ValueError("Invalid datetime format")

            # For full datetime formats (ISO8601 and RFC 2822), find entry with closest datetime
            closest_entry = None
            min_time_diff = float("inf")

            for entry in self.archive_handler.entries:
                time_diff = abs(
                    (entry.startedDateTime - target_datetime).total_seconds()
                )
                if time_diff < min_time_diff:
                    min_time_diff = time_diff
                    closest_entry = entry

            if not closest_entry:
                raise HTTPException(
                    status_code=404, detail="No entry found at specified time"
                )

            index = getattr(closest_entry, "index", None)
            if index is None:
                index = self.find_entry_index_by_id(closest_entry.id)
                if index is None:
                    raise HTTPException(
                        status_code=404, detail="Could not determine entry index"
                    )

            self.stream_replay.set_cursor(index)
            return index
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Invalid datetime format. Expected ISO8601 (YYYY-MM-DDThh:mm:ss.sssZ), RFC 2822 (e.g., 'Tue, 08 Apr 2025 18:52:05 GMT'), or simple time (HH:MM:SS[.ms])",
            )

    # TODO - This seems to replicate quite a lot of the logic of the others
    async def handle_generic_request(self, request: Request) -> Response:
        """Handle an incoming request.

        Args:
            request: The FastAPI request object

        Returns:
            HTTP response
        """
        # We need to reconstruct the URL to find in the HAR file
        # This is because we're getting requests like http://localhost:8000/some/path
        # but the HAR file has URLs like https://original.site.com/some/path

        # Get the full request path
        request_path = get_path_from_url(str(request.url))

        # Check if there's an entry with a matching path
        matching_entry = None
        for entry in self.archive_handler.entries:
            entry_path = get_path_from_url(entry.request.url)
            if entry_path == request_path:
                matching_entry = entry
                break

        if matching_entry:
            request_url = matching_entry.request.url
        else:
            # If no matching path, use the full URL (will likely 404)
            request_url = str(request.url)

        request_time = datetime.now()

        # Get the next response
        content, headers, status_code = self.stream_replay.get_next_response(
            request_url, request_time
        )

        if not content:
            raise HTTPException(
                status_code=404,
                detail=f"No matching entry found for path: {request_path}",
            )

        # Create response
        response = Response(content=content, headers=headers, status_code=status_code)
        return response

    def get_stream_info(self) -> Dict[str, Any]:
        """Get information about the stream.

        Returns:
            Dictionary with stream information
        """
        # Get counts
        manifest_entries = self.archive_handler.get_tracked_manifest_entries()
        segment_entries = self.archive_handler.get_segment_entries()

        return {
            "file_path": self.har_path,
            "stream_type": self.archive_handler.get_stream_type(),
            "manifest_url": self.archive_handler.manifest_url_tracked,
            "entries_count": len(self.archive_handler.entries),
            "manifest_count": len(manifest_entries),
            "segment_count": len(segment_entries),
        }

    # TODO - too much overlap with get_stream_info. This should just be tracking the cursor
    def get_stream_status(self) -> Dict[str, Any]:
        """Get the current status of the stream replay.

        Returns:
            Dictionary with stream status
        """
        current_manifest_url = None

        if self.stream_replay.manifest_entries and self.stream_replay.cursor < len(
            self.stream_replay.manifest_entries
        ):
            current_manifest_url = self.stream_replay.manifest_entries[
                self.stream_replay.cursor
            ].request.url

        return {
            "har_file": self.har_path,
            "stream_type": self.archive_handler.get_stream_type(),
            "mode": self.stream_replay.mode,
            "current_manifest": current_manifest_url,
            "started_at": self.stream_replay.replay_start_time.isoformat()
            if self.stream_replay.replay_start_time
            else None,
            "is_active": self.has_started,
            "manifest_index": self.stream_replay.cursor,
        }

    # TODO - move the logic to the HarHandler class
    def find_entry_index_by_id(self, id: str) -> Optional[int]:
        """Find an entry by its ID.

        Args:
            id: The ID of the entry
        """
        return next(
            (
                index
                for index, entry in enumerate(self.archive_handler.entries)
                if entry.id == id
            ),
            None,
        )
