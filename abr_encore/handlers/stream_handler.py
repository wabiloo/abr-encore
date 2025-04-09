from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, Request, Response

from abr_encore.core.models import HarEntry

from ..core.parser import HarParser
from ..core.replay import ReplayMode, StreamReplay
from ..utils.url_utils import get_path_from_url


class StreamHandler:
    def __init__(self, har_path: str):
        """Initialize the stream handler.

        Args:
            har_path: Path to the HAR file
        """
        self.har_parser = HarParser(har_path)
        self.stream_replay = StreamReplay(self.har_parser)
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
        # If this is the first call, initialize the stream
        if not self.has_started:
            # Initialize the stream
            content, headers = self.stream_replay.get_initial_manifest()
            self.has_started = True
        else:
            # Get the next manifest based on the current mode
            request_time = datetime.now()
            content, headers, status_code = self.stream_replay.get_next_manifest(
                request_time
            )

        if not content:
            raise HTTPException(status_code=404, detail="No manifest found in HAR file")

        # Create response
        response = Response(content=content, headers=headers)

        # Log the manifest index
        print(f"Manifest index: {self.stream_replay.current_manifest_index}")
        return response

    async def jump_to_entry(self, id: str) -> None:
        """Jump to an entry by its ID.

        Args:
            id: The ID of the entry
        """
        index = self.find_entry_index_by_id(id)
        if index is None:
            raise HTTPException(status_code=404, detail="Entry not found")
        self.stream_replay.set_next_index(index)
        return index

    async def handle_request(self, request: Request) -> Response:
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
        for entry in self.har_parser.entries:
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
        stream_type = "hls" if self.har_parser.stream_type.is_hls else "dash"

        # Get counts
        manifest_entries = self.har_parser.get_manifest_entries()
        segment_entries = self.har_parser.get_segment_entries()

        return {
            "file_path": self.har_path,
            "stream_type": stream_type,
            "manifest_url": self.har_parser.stream_type.manifest_url,
            "entries_count": len(self.har_parser.entries),
            "manifest_count": len(manifest_entries),
            "segment_count": len(segment_entries),
        }

    def get_stream_status(self) -> Dict[str, Any]:
        """Get the current status of the stream replay.

        Returns:
            Dictionary with stream status
        """
        stream_type = "hls" if self.har_parser.stream_type.is_hls else "dash"
        current_manifest_url = None

        if (
            self.stream_replay.manifest_entries
            and self.stream_replay.current_manifest_index
            < len(self.stream_replay.manifest_entries)
        ):
            current_manifest_url = self.stream_replay.manifest_entries[
                self.stream_replay.current_manifest_index
            ].request.url

        return {
            "har_file": self.har_path,
            "stream_type": stream_type,
            "mode": self.stream_replay.mode,
            "current_manifest": current_manifest_url,
            "started_at": self.stream_replay.start_time.isoformat()
            if self.stream_replay.start_time
            else None,
            "is_active": self.has_started,
            "manifest_index": self.stream_replay.current_manifest_index,
        }

    def find_entry_index_by_id(self, id: str) -> Optional[int]:
        """Find an entry by its ID.

        Args:
            id: The ID of the entry
        """
        return next(
            (
                index
                for index, entry in enumerate(self.har_parser.entries)
                if entry.id == id
            ),
            None,
        )
