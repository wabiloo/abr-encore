import sys
from pathlib import Path

from loguru import logger

# Global constants
LOG_DIR = Path.home() / ".abr_encore"
LOG_FILE = LOG_DIR / "server_stdout.log"

# Ensure log directory exists
LOG_DIR.mkdir(parents=True, exist_ok=True)


# Define custom log levels only if they don't already exist
def setup_custom_levels():
    """Set up custom log levels for the application."""
    # Check if UVICORN level already exists before adding it
    if not any(level.name == "SERVER" for level in logger._core.levels.values()):
        logger.level("SERVER", no=15, color="<cyan>")


# Initialize custom levels at module import time
setup_custom_levels()


# Custom format function to replace 'WARNING' with 'WARN'
def format_record(record):
    level_name = record["level"].name
    if level_name == "WARNING":
        level_name = "WARN"
    return f"<green>{record['time']:HH:mm:ss}</green> | <level>{level_name:<6}</level> | <level>{record['message']}</level>\n"


def configure_logger(debug=False):
    """Configure the logger with the appropriate format and level.

    Args:
        debug: Whether to enable debug logging
    """
    # Ensure custom levels are set up
    setup_custom_levels()

    # Remove existing handlers
    logger.remove()

    # Add stderr handler with minimal format for console
    logger.add(
        sys.stderr,
        level="DEBUG" if debug else "INFO",
        format=format_record,
    )

    # Add file handler with appropriate format based on debug mode
    if debug:
        # Detailed format for debug mode
        logger.add(
            LOG_FILE,
            level="DEBUG",  # This will include DEBUG, UVICORN, INFO and above
            format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <6}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
            rotation="10 MB",
            retention="1 week",
            enqueue=True,
            backtrace=True,
            diagnose=True,
        )
        logger.debug("Debug mode enabled, showing detailed logs")
        logger.debug(f"Logging full details to {LOG_FILE}")
    else:
        # Simplified format for normal mode
        logger.add(
            LOG_FILE,
            level="SERVER",  # This will include SERVER, INFO and above but not DEBUG
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <6}</level> | <level>{message}</level>",
            rotation="10 MB",
            retention="1 week",
            enqueue=True,
        )
