#!/usr/bin/env python
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import click
import requests
from loguru import logger

STATE_FILE = Path.home() / ".abr_encore" / "server_state.json"
LOG_FILE = Path.home() / ".abr_encore" / "server_stdout.log"

# Configure loguru
# logger.remove()  # Remove default handler
logger.add(
    sys.stderr,
    level="INFO",
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
)


def configure_logger(debug=False):
    """Configure the logger with the appropriate format and level."""
    logger.remove()  # Remove all handlers

    # Add stderr handler with minimal format for console
    logger.add(
        sys.stderr,
        level="DEBUG" if debug else "INFO",
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
    )

    # Add file handler with appropriate format based on debug mode
    if debug:
        # Detailed format for debug mode
        logger.add(
            LOG_FILE,
            level="DEBUG",
            format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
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
            level="INFO",
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
            rotation="10 MB",
            retention="1 week",
            enqueue=True,
        )


def ensure_state_dir():
    """Ensure the state directory exists."""
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)


def save_state(pid, host, port, har_file):
    """Save server state to file."""
    ensure_state_dir()
    with open(STATE_FILE, "w") as f:
        json.dump({"pid": pid, "host": host, "port": port, "har_file": har_file}, f)


def load_state():
    """Load server state from file."""
    if not STATE_FILE.exists():
        return None
    with open(STATE_FILE, "r") as f:
        return json.load(f)


def server_running():
    """Check if the server is running."""
    state = load_state()
    if not state:
        return False
    try:
        os.kill(state["pid"], 0)
        return True
    except:
        return False


def make_api_request(method, endpoint, params=None, error_prefix="Request failed"):
    """Make an API request to the server and handle errors consistently.

    Args:
        method: HTTP method ('get' or 'post')
        endpoint: API endpoint (without leading slash)
        params: Query parameters or data to send
        error_prefix: Prefix for error messages

    Returns:
        The JSON response if successful
    """
    if not server_running():
        click.echo(click.style("Server is not running.", fg="red"))
        return None

    state = load_state()
    url = f"http://{state['host']}:{state['port']}/{endpoint}"

    try:
        if method.lower() == "get":
            resp = requests.get(url, params=params)
        else:  # post
            resp = requests.post(url, params=params)

        resp.raise_for_status()
        return resp.json()
    except requests.HTTPError as e:
        # Try to get the detailed error message from the server
        try:
            error_detail = e.response.json().get("detail", str(e))
            click.echo(click.style(f"{error_prefix}: {error_detail}", fg="red"))
        except:
            click.echo(click.style(f"{error_prefix}: {str(e)}", fg="red"))
    except requests.RequestException as e:
        click.echo(click.style(f"{error_prefix}: {str(e)}", fg="red"))

    return None


@click.group()
@click.pass_context
def cli(ctx):
    """ABR Encore - HLS/DASH Stream Replay Tool"""
    ctx.ensure_object(dict)
    ctx.obj["debug"] = False


# -- START --
@cli.command()
@click.argument("har_file", type=click.Path(exists=True))
@click.option("--host", default="127.0.0.1", help="Host to bind the server to")
@click.option("--port", default=8000, help="Port to bind the server to")
@click.option(
    "--mode",
    type=click.Choice(["time", "next"]),
    default="time",
    help="Replay mode: 'time' (respect original timing) or 'next' (sequential)",
)
@click.option(
    "--debug",
    is_flag=True,
    help="Enable debug mode with verbose logging",
)
def start(har_file, host, port, mode, debug):
    """Start the stream replay server."""
    if server_running():
        click.echo(click.style("Server is already running.", fg="red"))
        return

    # Configure logger based on debug flag
    configure_logger(debug)

    # Import here to avoid potential circular imports
    from abr_encore.api.app import run_server

    # Save the state file so other encore commands can interact with this server
    ensure_state_dir()
    pid = os.getpid()
    save_state(pid, host, port, har_file)

    try:
        # Run the server directly in this process
        run_server(har_file, host, port, mode)
    except KeyboardInterrupt:
        click.echo(click.style("\nServer stopped with Ctrl+C", fg="yellow"))
        # Remove the state file when stopping
        if os.path.exists(STATE_FILE):
            os.unlink(STATE_FILE)
    except Exception as e:
        click.echo(click.style(f"Server error: {str(e)}", fg="red"))
        # Remove the state file on error
        if os.path.exists(STATE_FILE):
            os.unlink(STATE_FILE)


# --- URL ---
@cli.command()
def url():
    """Get the server URL."""
    click.echo(get_server_url())


def get_server_url():
    """Get the server URL."""
    state = load_state()

    # Show some key information about the archive
    info_data = make_api_request(
        "get", "api/info", error_prefix="Failed to get stream info"
    )
    if not info_data:
        raise click.ClickException("Failed to get stream info")

    if info_data["stream_type"] == "hls":
        return f"http://{state['host']}:{state['port']}/stream.m3u8"
    elif info_data["stream_type"] == "dash":
        return f"http://{state['host']}:{state['port']}/stream.mpd"


# --- STOP ---
@cli.command()
def stop():
    """Stop the stream replay server."""
    if not server_running():
        click.echo(click.style("Server is not running.", fg="red"))
        return

    state = load_state()
    os.kill(state["pid"], signal.SIGTERM)
    STATE_FILE.unlink()
    click.echo(f"Server (pid {state['pid']}) stopped.")


# --- MODE ---
@cli.command()
@click.option(
    "--mode",
    type=click.Choice(["time", "next"]),
    required=True,
    help="Replay mode: 'time' (respect original timing) or 'next' (sequential)",
)
def mode(mode):
    """Set the replay mode."""
    result = make_api_request(
        "post", f"api/mode/{mode}", error_prefix="Failed to set mode"
    )
    if result:
        click.echo(f"Replay mode set to: {mode}")


# --- RESTART ---
@cli.command()
def restart():
    """Restart the stream replay."""
    result = make_api_request(
        "post", "api/restart", error_prefix="Failed to restart stream"
    )
    if result:
        click.echo("Stream replay restarted")


# --- GOTO ---
@cli.command()
@click.option("--id", help="ID of the entry to jump to")
@click.option("--index", type=int, help="Index of the entry to jump to")
@click.option(
    "--time",
    type=str,
    help="Time to jump to: ISO8601, RFC 2822, or simple time (HH:MM:SS[.ms])",
)
@click.option("--plus", type=int, help="Number of entries to jump forward")
@click.option("--next", is_flag=True, help="Move forward 1 entry")
@click.option("--start", is_flag=True, help="Move to the first entry")
def goto(id=None, index=None, time=None, plus=None, next=False, start=False, end=False):
    """Jump to a specific point in the stream using ID, index, time, or plus."""
    if (
        id is None
        and index is None
        and time is None
        and plus is None
        and not next
        and not start
    ):
        click.echo(
            click.style(
                "Error: One of --id, --index, --time, --plus, or --next must be specified",
                fg="red",
            )
        )
        return

    params = {}
    if id is not None:
        params["id"] = id
    elif index is not None:
        params["index"] = index
    elif time is not None:
        params["time"] = time
    elif plus is not None:
        params["plus"] = plus
    elif next:
        params["plus"] = 1
    elif start:
        params["index"] = 0

    result = make_api_request(
        "post", "api/goto", params=params, error_prefix="Failed to jump"
    )
    if result and "status" in result:
        click.echo(result["status"])


# --- STATUS ---
@cli.command()
def status():
    """Get the current status of the stream replay."""
    status_data = make_api_request(
        "get", "api/status", error_prefix="Failed to get status"
    )
    if status_data:
        click.echo(json.dumps(status_data, indent=2))


# --- INFO ---
@cli.command()
def info():
    """Get information about the loaded stream."""
    info_data = make_api_request(
        "get", "api/info", error_prefix="Failed to get stream info"
    )
    if info_data:
        click.echo(json.dumps(info_data, indent=2))


# --- LOGS ---
@cli.group()
def logs():
    """Show server logs."""
    if not server_running():
        click.echo(click.style("Server not running.", fg="red"))
        return


@logs.command()
def tail():
    click.echo(
        click.style("Attaching to server logs (press Ctrl+C to exit)...", fg="green")
    )
    try:
        subprocess.run(["tail", "-f", str(LOG_FILE)])
    except KeyboardInterrupt:
        click.echo(click.style("Detached from logs.", fg="yellow"))


if __name__ == "__main__":
    cli()
