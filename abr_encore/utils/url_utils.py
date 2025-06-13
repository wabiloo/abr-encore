import os
import tempfile
from typing import Dict, Optional
from urllib.parse import parse_qs, urljoin, urlparse

import aiohttp
import starlette
import yarl
from fastapi import HTTPException


def get_path_from_url(url: str | yarl.URL | starlette.datastructures.URL) -> str:
    """Extract the path from a URL.

    Args:
        url: The URL to parse

    Returns:
        The path component of the URL
    """
    if isinstance(url, yarl.URL) or isinstance(url, starlette.datastructures.URL):
        return url.path
    else:
        return urlparse(url).path


def get_query_params(url: str) -> Dict[str, str]:
    """Extract query parameters from a URL.

    Args:
        url: The URL to parse

    Returns:
        Dictionary of query parameters
    """
    parsed = urlparse(url)
    query_params = parse_qs(parsed.query)

    # Convert lists to single values
    return {k: v[0] if v else "" for k, v in query_params.items()}


def get_base_url(url: str) -> str:
    """Get the base URL (scheme + netloc).

    Args:
        url: The URL to parse

    Returns:
        The base URL
    """
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def is_relative_url(url: str) -> bool:
    """Check if a URL is relative.

    Args:
        url: The URL to check

    Returns:
        True if the URL is relative, False otherwise
    """
    parsed = urlparse(url)
    return not parsed.netloc


def resolve_relative_url(base_url: str, relative_url: str) -> str:
    """Resolve a relative URL against a base URL.

    Args:
        base_url: The base URL
        relative_url: The relative URL

    Returns:
        The absolute URL
    """
    return urljoin(base_url, relative_url)


async def download_file(url: str, filename: Optional[str] = None) -> str:
    """Download a file from a URL and save it to a temporary location.

    Args:
        url: The URL to download from
        filename: Optional filename to use (if not provided, will be extracted from URL)

    Returns:
        Path to the downloaded file

    Raises:
        HTTPException: If the download fails
    """
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            if response.status != 200:
                raise HTTPException(
                    status_code=response.status,
                    detail=f"Failed to download file from {url}",
                )

            # Get filename from URL if not provided
            if not filename:
                content_disposition = response.headers.get("content-disposition", "")
                if "filename=" in content_disposition:
                    filename = content_disposition.split("filename=")[1].strip('"')
                else:
                    filename = os.path.basename(urlparse(url).path)
                    if not filename:
                        filename = "downloaded_file.har"

            # Create a temporary file
            temp_dir = tempfile.gettempdir()
            file_path = os.path.join(temp_dir, filename)

            # Save the file
            with open(file_path, "wb") as f:
                while True:
                    chunk = await response.content.read(8192)
                    if not chunk:
                        break
                    f.write(chunk)

            return file_path
