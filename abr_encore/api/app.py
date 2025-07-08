import os
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from loguru import logger
from trace_shrink.formats import Format

from ..core.request_handler import RequestHandler
from ..utils.url_utils import download_file
from .models import ReplayModeEnum, StreamStatus, TraceFileInfo


def create_app(
    trace_file_path: str,
    mode: str = "time",
    request_handler: RequestHandler | None = None,
) -> FastAPI:
    """Create the FastAPI application with pre-initialized handler.

    Args:
        trace_file_path: Path to the trace file (HAR or Proyxman, as supported by trace-shrink)
        mode: Replay mode (time or next)
        request_handler: Existing stream handler

    Returns:
        FastAPI application
    """
    # Create the FastAPI app
    app = FastAPI(
        title="ABR Encore",
        description="A tool to replay HLS or DASH streams from trace files",
        version="0.2.0",
    )

    # Initialize the stream handler
    if request_handler is None:
        try:
            request_handler = RequestHandler(trace_file_path)
            request_handler.set_replay_mode(mode)
        except Exception as e:
            # This will be shown at startup
            print(f"Error initializing stream handler: {str(e)}")
            raise

    @app.head("/")
    async def head():
        """Head request to check if the stream is available."""

        # We need to avoid the HEAD request to be counted as a request, as it messes up with the cursor
        return {"status": "Stream is available"}

    @app.get("/api/info", response_model=TraceFileInfo)
    async def get_stream_info():
        """Get information about the loaded stream."""
        return request_handler.get_stream_info()

    @app.get("/api/status", response_model=StreamStatus)
    async def get_stream_status():
        """Get the current status of the stream replay."""
        return request_handler.get_stream_status()

    @app.post("/api/mode/{mode}")
    async def set_replay_mode(mode: ReplayModeEnum):
        """Set the replay mode."""
        request_handler.set_replay_mode(mode)
        return {"mode": mode, "status": "mode updated"}

    @app.post("/api/restart")
    async def restart_stream():
        """Reset the stream to its initial state."""
        request_handler.restart()
        return {"status": "Stream restarted"}

    @app.post("/api/goto")
    async def jump_to_entry(
        plus: Optional[int] = None,
        id: Optional[str] = None,
        index: Optional[int] = None,
        time: Optional[str] = None,
    ):
        """Move the cursor to a specific entry in the stream. The next request will use it as reference to calculate the next one.

        Args:
            plus: Number of entries to jump forward
            id: Entry ID to jump to
            index: Entry index to jump to
            time: Datetime string in one of these formats:
                 - ISO8601 format (e.g., "2023-01-01T12:00:00.000Z")
                 - RFC 2822 format (e.g., "Tue, 08 Apr 2025 18:52:05 GMT")
                 - Simple time format (e.g., "18:52:05" or "18:52:05.671") - finds entry with closest time regardless of date, in UTC
        """
        if id is not None:
            result_index = await request_handler.move_cursor_to_entry_with_id(id)
            return {
                "status": f"Stream jumped to entry with ID {id} (index {result_index})"
            }
        elif plus is not None:
            result_index = await request_handler.move_cursor_forward(plus)
            return {"status": f"Stream jumped to index {result_index}"}
        elif index is not None:
            result_index = await request_handler.move_cursor_to_index(index)
            return {"status": f"Stream jumped to index {result_index}"}
        elif time is not None:
            result_index = await request_handler.move_cursor_to_time(time)
            return {
                "status": f"Stream jumped to time {time} UTC (index {result_index})"
            }
        else:
            raise HTTPException(
                status_code=400,
                detail="One of 'id', 'index', or 'time' query parameters must be provided",
            )

    @app.post("/api/load")
    async def load_har_file(url: str, filename: Optional[str] = None):
        """Load a new HAR file from a URL.

        Args:
            url: URL of the HAR file to download
            filename: Optional filename to use for the downloaded file
        """
        try:
            # Download the HAR file
            file_path = await download_file(url, filename)

            # Create a new stream handler with the downloaded file
            new_handler = RequestHandler(file_path)
            new_handler.set_replay_mode(request_handler.stream_replay.mode)

            # Replace the old handler with the new one
            request_handler = new_handler

            # Restart the stream
            request_handler.restart()

            return {
                "status": "success",
                "message": "HAR file loaded successfully",
                "file_path": file_path,
            }
        except Exception as e:
            raise HTTPException(
                status_code=500, detail=f"Failed to load HAR file: {str(e)}"
            )

    @app.get("/api/manifests")
    async def get_manifest_urls():
        """Get all unique manifest URLs."""
        candidate_urls = request_handler.archive_reader.get_abr_manifest_urls()
        return {"manifests": [str(url.url) for url in candidate_urls]}

    @app.get("/stream.mpd")
    async def get_dash_manifest():
        """Get the next DASH manifest."""
        # Validate that this is a DASH stream
        if request_handler.stream_replay.manifest_stream.format != Format.DASH:
            raise HTTPException(
                status_code=400,
                detail="This HAR file does not contain a DASH stream",
            )

        # return a redirection to the path
        return RedirectResponse(
            url=request_handler.stream_replay.manifest_stream.get_original_path()
        )

    @app.get("/stream.m3u8")
    async def get_hls_manifest():
        """Get the next HLS manifest."""
        # Validate that this is an HLS stream
        if request_handler.stream_replay.manifest_stream.format != Format.HLS:
            raise HTTPException(
                status_code=400,
                detail="This HAR file does not contain an HLS stream",
            )
        # return a redirection to the path
        return RedirectResponse(
            url=request_handler.stream_replay.manifest_stream.get_original_path()
        )

    @app.get("/{path:path}")
    async def handle_stream_request(request: Request, path: str):
        """Handle any stream request."""
        return await request_handler.handle_generic_request(request)

    return app


def run_server(
    har_file_path: str, host: str = "0.0.0.0", port: int = 8050, mode: str = "time"
):
    """Run the server with the specified HAR file.

    Args:
        har_file_path: Path to the HAR file
        host: Host to run the server on
        port: Port to run the server on
        mode: Replay mode (time or next)
    """
    import logging

    import uvicorn

    # Import from our centralized logging module
    from ..utils.logging import setup_custom_levels

    # Ensure custom levels are set up (should already be if using the CLI)
    setup_custom_levels()

    # Configure uvicorn's logger to use loguru
    class InterceptHandler(logging.Handler):
        def emit(self, record):
            # Get original level
            try:
                level = logger.level(record.levelname).name
            except ValueError:
                level = record.levelno

            # Use custom SERVER level for all uvicorn logs
            if record.name.startswith("uvicorn"):
                level = "SERVER"

            # Find caller from where originated the logged message
            frame, depth = logging.currentframe(), 2
            while frame.f_code.co_filename == logging.__file__:
                frame = frame.f_back
                depth += 1

            logger.opt(depth=depth, exception=record.exc_info).log(
                level, record.getMessage()
            )

    # Get the current log level from loguru
    log_level = logger._core.min_level
    is_debug = log_level <= 10  # DEBUG level is 10

    # Intercept everything at the root logger
    logging.getLogger().handlers = [InterceptHandler()]
    # Set log level based on current loguru level
    logging.getLogger().setLevel(logging.DEBUG if is_debug else logging.INFO)
    # Remove all default handlers from uvicorn loggers
    logging.getLogger("uvicorn").handlers = []
    logging.getLogger("uvicorn.access").handlers = []
    logging.getLogger("uvicorn.error").handlers = []

    # Set specific uvicorn loggers level too
    logging.getLogger("uvicorn").setLevel(logging.DEBUG if is_debug else logging.INFO)
    logging.getLogger("uvicorn.access").setLevel(
        logging.DEBUG if is_debug else logging.INFO
    )
    logging.getLogger("uvicorn.error").setLevel(
        logging.DEBUG if is_debug else logging.INFO
    )

    # Ensure the HAR file exists
    if not os.path.exists(har_file_path):
        raise FileNotFoundError(f"HAR file not found: {har_file_path}")

    # Create the RequestHandler only once and reuse it
    logger.debug(f"Loading HAR file: {har_file_path}")
    request_handler = RequestHandler(har_file_path)

    logger.info(f"Replay mode set to: {mode}")
    request_handler.set_replay_mode(mode)

    app = create_app(har_file_path, mode, request_handler)

    # Get stream info from the existing handler
    stream_info = request_handler.get_stream_info()
    logger.info(f"Original stream: {stream_info.get('manifest_url')}")
    logger.info(f"Manifest entries: {stream_info.get('manifest_count')}")
    if "dash" in stream_info["stream_type"]:
        logger.info(f"DASH stream to replay: http://{host}:{port}/stream.mpd")
    elif "hls" in stream_info["stream_type"]:
        logger.info(f"HLS stream to replay: http://{host}:{port}/stream.m3u8")

    # Run the server with log config configured to use our interceptor
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_config=None,
        log_level="debug" if is_debug else "info",
    )


def main():
    """Run the application with default settings for backward compatibility.

    Note: This function is kept for backward compatibility.
    For new code, use run_server() with explicit arguments.
    """
    import sys

    if len(sys.argv) > 1:
        print("Warning: Command-line arguments are ignored in this mode.")
        print("For command-line usage, run 'python main.py' instead.")

    # Use a default HAR file if available
    sample_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "samples"
    )
    har_files = (
        [f for f in os.listdir(sample_dir) if f.endswith(".har")]
        if os.path.exists(sample_dir)
        else []
    )

    if har_files:
        default_har = os.path.join(sample_dir, har_files[0])
        print(f"Using default HAR file: {default_har}")
        run_server(default_har)
    else:
        print(
            "Error: No default HAR file found. Please specify a HAR file using the CLI."
        )
        print("Usage: python main.py <har_file>")
        sys.exit(1)


if __name__ == "__main__":
    main()
