#!/usr/bin/env python
import argparse
import os
import sys

from abr_encore.api.app import run_server


def main():
    """Parse command line arguments and run the server."""
    parser = argparse.ArgumentParser(
        description="Replay HLS or DASH streams from HAR files"
    )
    parser.add_argument("har_file", help="Path to the HAR file")
    parser.add_argument(
        "--port", type=int, default=8000, help="Port to run the server on"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host to run the server on")
    parser.add_argument(
        "--mode",
        choices=["time", "next"],
        default="time",
        help="Replay mode: 'time' (respect original timing) or 'next' (sequential)",
    )

    args = parser.parse_args()

    # Check if the HAR file exists
    if not os.path.exists(args.har_file):
        print(f"Error: HAR file not found: {args.har_file}")
        sys.exit(1)

    # Run the server with the HAR file
    run_server(args.har_file, args.host, args.port, args.mode)


if __name__ == "__main__":
    main()
