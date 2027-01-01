"""Tests for the fallback used when an album page redirects in a loop."""

import httpx
import pytest

from beetsplug.bandcamp import BandcampPlugin

from beetcamp import app_api, http

SUBDOMAIN_URL = "https://label.bandcamp.com/album/some-album"
CUSTOM_URL = "https://shop.label.com/album/some-album"

ALBUM = {
    "title": "Some Album",
    "bandcamp_url": CUSTOM_URL,
    "art_id": 123,
    "band": {"band_id": 1, "name": "Label", "location": "Chicago, Illinois"},
    "tralbum_artist": "Label",
    "tracks": [
        {
            "title": title,
            "track_num": num,
            "duration": 3725.9,
            "band_name": artist,
            "track_url": f"https://shop.label.com/track/{num}",
        }
        for num, (artist, title) in enumerate(
            [("A", "One & Two"), ("B, C", "Two"), ("D", "Three"), ("E", "Four")], 1
        )
    ],
    "credits": "Mastered by X",
    "about": "About",
    "release_date": 1795651200,
    "tags": [{"name": "Footwork"}, {"name": "Chicago"}],
    "label": None,
}


@pytest.fixture
def search_results():
    return [
        {"id": 8, "band_id": 9, "item_url_path": "https://x.com/album/some-album"},
        {"id": 2, "band_id": 1, "item_url_path": CUSTOM_URL},
    ]


@pytest.fixture
def requested(monkeypatch, search_results):
    """Emulate Bandcamp where both addresses of the album redirect to each other."""
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.startswith("/album/"):
            loop = {SUBDOMAIN_URL: CUSTOM_URL, CUSTOM_URL: SUBDOMAIN_URL}
            return httpx.Response(301, headers={"location": loop[str(request.url)]})
        if "tralbum_details" in request.url.path:
            assert dict(request.url.params) == {
                "band_id": "1",
                "tralbum_type": "a",
                "tralbum_id": "2",
            }
            return httpx.Response(200, json=ALBUM)
        return httpx.Response(200, json={"auto": {"results": search_results}})

    client = httpx.Client(transport=httpx.MockTransport(handler), max_redirects=5)
    monkeypatch.setattr(http, "_client", client)
    http.http_get_text.cache_clear()
    app_api.get_album_json.cache_clear()
    yield requests
    http.http_get_text.cache_clear()
    app_api.get_album_json.cache_clear()


@pytest.mark.usefixtures("requested")
@pytest.mark.parametrize("url", [SUBDOMAIN_URL, CUSTOM_URL])
def test_redirect_loop_falls_back_to_app_api(url):
    album = BandcampPlugin().album_for_id(url)

    assert album
    assert album.album == "Some Album"
    assert album.artist == "Various Artists"
    assert album.label == "Label"
    assert album.album_id == CUSTOM_URL
    assert album.media == "Digital Media"
    assert (album.year, album.month, album.day) == (2026, 11, 26)
    assert album.country == "US"
    assert [(t.index, t.artist, t.title, t.length) for t in album.tracks] == [
        (1, "A", "One & Two", 3725),
        (2, "B, C", "Two", 3725),
        (3, "D", "Three", 3725),
        (4, "E", "Four", 3725),
    ]


@pytest.mark.parametrize(
    "search_results",
    [[], [{"id": 8, "band_id": 9, "item_url_path": "https://x.com/album/some-album"}]],
)
def test_another_album_is_never_returned(requested, search_results):
    assert BandcampPlugin().album_for_id(SUBDOMAIN_URL) is None
    assert not any("tralbum_details" in str(r.url) for r in requested), search_results


def test_unexpected_response_is_handled(monkeypatch, requested):
    monkeypatch.setitem(ALBUM, "tracks", [{}])

    assert BandcampPlugin().album_for_id(SUBDOMAIN_URL) is None
    assert requested
