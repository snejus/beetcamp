import atexit
import re
from functools import cache, partial
from html import unescape
from typing import Any

import beets
import httpx

USER_AGENT = f"beets/{beets.__version__} +https://beets.io/"

_client = httpx.Client(headers={"User-Agent": USER_AGENT}, max_redirects=5)

_rm_single_quote_dot = partial(re.compile(r"'|(?<=\d)\.(?=\d)").sub, "")
_non_ascii_to_dash = partial(re.compile(r"\W", flags=re.ASCII).sub, "-")
_squeeze_dashes = partial(re.compile(r"--+").sub, "-")


@atexit.register
def close_client() -> None:
    """Close the http client at exit."""
    _client.close()


@cache
def http_get_text(url: str) -> str:
    """Return text contents of the url."""

    response = _client.get(url, follow_redirects=True)
    response.raise_for_status()

    return unescape(response.text)


def http_get_redirect(url: str) -> str | None:
    """Return the address the url redirects to, if any."""
    response = _client.get(url, follow_redirects=False)
    return str(response.next_request.url) if response.next_request else None


def http_get_json(url: str, **kwargs: Any) -> Any:
    """Return decoded json response from a GET request."""
    response = _client.get(url, **kwargs, follow_redirects=True)
    response.raise_for_status()
    return response.json()


def http_post_json(url: str, **kwargs: Any) -> Any:
    """Return decoded json response from a POST request."""
    response = _client.post(url, **kwargs, follow_redirects=True)
    response.raise_for_status()
    return response.json()


def urlify(pretty_string: str) -> str:
    """Transform a string into bandcamp url."""
    name = _rm_single_quote_dot(pretty_string.lower())
    return _squeeze_dashes(_non_ascii_to_dash(name)).strip("-")
