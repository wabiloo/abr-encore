from urllib.parse import urlparse, parse_qs, urljoin
from typing import Optional, Dict


def get_path_from_url(url: str) -> str:
    """Extract the path from a URL.

    Args:
        url: The URL to parse

    Returns:
        The path component of the URL
    """
    parsed = urlparse(url)
    return parsed.path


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