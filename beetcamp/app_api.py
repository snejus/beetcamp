"""Album metadata from Bandcamp's app API, for pages that cannot be downloaded.

Labels with a custom domain may be unreachable without a browser: the bandcamp.com
subdomain redirects to the custom domain, which redirects straight back.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import cache
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin, urlsplit

from .http import http_get_json, http_get_redirect, http_post_json
from .json_search import SEARCH_API_URL

if TYPE_CHECKING:
    from .helpers import JSONDict

ALBUM_API_URL = "https://bandcamp.com/api/mobile/25/tralbum_details"


def _without_query(url: str) -> str:
    return urlsplit(url)._replace(query="", fragment="").geturl().rstrip("/")


def find_album(url: str) -> JSONDict | None:
    """Return the search result for exactly this album url.

    The search index knows only one of the two addresses, so accept both.
    """
    urls = {_without_query(u) for u in (url, http_get_redirect(url)) if u}
    for parts in map(urlsplit, sorted(urls)):
        slug = parts.path.rpartition("/")[2]
        # label.bandcamp.com -> label, shop.label.com -> label
        labels = (parts.hostname or "").removesuffix(".bandcamp.com").split(".")
        name = labels[-2] if len(labels) > 1 else labels[0]
        payload = {
            "fan_id": None,
            "full_page": False,
            "search_filter": "a",
            "search_text": f"{name} {slug.replace('-', ' ')}",
        }
        data = http_post_json(SEARCH_API_URL, json=payload)
        for result in (data.get("auto") or {}).get("results") or []:
            if _without_query(result.get("item_url_path") or "") in urls:
                return result  # type: ignore[no-any-return]

    return None


def _duration(seconds: float | None) -> str:
    minutes, secs = divmod(int(seconds or 0), 60)
    hours, minutes = divmod(minutes, 60)
    return f"P{hours:02}H{minutes:02}M{secs:02}S"


def to_page_metadata(album: JSONDict) -> JSONDict:
    """Convert an app API album to the JSON that is embedded in album pages."""
    url, band = album["bandcamp_url"], album["band"]
    album_artist = album["tralbum_artist"]

    # the API does not tell the format of physical media, thus only digital is given
    release: JSONDict = {
        "@id": url,
        "name": album["title"],
        "musicReleaseFormat": "DigitalFormat",
        "additionalProperty": [{"name": "item_type", "value": "a"}],
    }
    if label := album.get("label"):
        release["recordLabel"] = {"name": label}

    tracks = []
    for position, track in enumerate(album["tracks"], 1):
        item: JSONDict = {
            "@id": track["track_url"],
            "name": track["title"],
            "duration": _duration(track.get("duration")),
        }
        if (artist := track.get("band_name")) and artist != album_artist:
            item["byArtist"] = {"name": artist}
        tracks.append({"position": track.get("track_num") or position, "item": item})

    meta: JSONDict = {
        "@id": url,
        "name": album["title"],
        "byArtist": {"name": album_artist},
        "publisher": {
            "@id": urljoin(url, "/").rstrip("/"),
            "name": band["name"],
            "foundingLocation": {"name": band.get("location") or ""},
        },
        "albumRelease": [release],
        "track": {"itemListElement": tracks},
        "keywords": [tag["name"] for tag in album.get("tags") or []],
        "description": album.get("about"),
        "creditText": album.get("credits"),
    }
    if timestamp := album.get("release_date"):
        meta["datePublished"] = datetime.fromtimestamp(timestamp, tz=UTC).strftime(
            "%d %b %Y %H:%M:%S GMT"
        )
    if art_id := album.get("art_id"):
        meta["image"] = f"https://f4.bcbits.com/img/a{art_id:010}_10.jpg"

    return meta


@cache
def get_album_json(url: str) -> str:
    """Return album page metadata as a JSON string, empty if it is not available."""
    if "/album/" not in url or not (result := find_album(url)):
        return ""

    params: dict[str, Any] = {
        "band_id": result["band_id"],
        "tralbum_type": "a",
        "tralbum_id": result["id"],
    }
    album = http_get_json(ALBUM_API_URL, params=params)
    if album.get("error"):
        return ""

    return json.dumps(to_page_metadata(album), ensure_ascii=False)
