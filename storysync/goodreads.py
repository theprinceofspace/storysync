"""Read Goodreads shelves through Goodreads' RSS feeds. No sign-in needed.

The RSS link at the bottom of any shelf includes a private key, which works whatever the
profile's privacy settings. A plain profile link works only for fully public profiles.
Each feed holds the 100 books most recently added to that shelf."""

import re
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, urlparse

import requests

from .storygraph import StoryGraphError as SourceError

BASE = "https://www.goodreads.com"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def user_id(profile: str) -> str:
    """Accepts a profile link, a shelf link, or just the number."""
    m = re.search(r"/(?:user/show|review/list(?:_rss)?)/(\d+)", profile or "") or re.fullmatch(r"\s*(\d+)\S*\s*", profile or "")
    return m.group(1) if m else ""


def feed_key(link: str) -> str:
    """The private key from a shelf's RSS link, if the link has one."""
    try:
        return parse_qs(urlparse((link or "").strip()).query).get("key", [""])[0]
    except ValueError:
        return ""


def _text(item, tag):
    el = item.find(tag)
    return (el.text or "").strip() if el is not None and el.text else ""


def parse(xml_text: str) -> list:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise SourceError(NOT_SHARED)
    if root.tag != "rss" or root.find("channel") is None:
        raise SourceError(NOT_SHARED)
    books = []
    for item in root.iter("item"):
        title, book_id = _text(item, "title"), _text(item, "book_id")
        if not title:
            continue
        isbn = _text(item, "isbn13") or _text(item, "isbn")
        isbn = "".join(ch for ch in isbn if ch.isdigit() or ch in "Xx").upper() or None
        books.append({
            "sg_id": f"gr:{book_id or title.lower()}",
            "title": title,
            "author": _text(item, "author_name"),
            "isbn": isbn if isbn and len(isbn) in (10, 13) else None,
            "exact": [f"gr-ed:{book_id}"] if book_id else [],
        })
    return books


NOT_SHARED = ("Goodreads wouldn't share this shelf. Paste the RSS link from the bottom of the Want to Read "
              "shelf instead (it includes a private key), or make the profile public.")


def _shelf(uid: str, shelf: str, key: str = "", session=None) -> list:
    http = session or requests
    params = {"shelf": shelf}
    if key:
        params["key"] = key
    try:
        r = http.get(f"{BASE}/review/list_rss/{uid}", params=params, headers={"User-Agent": UA}, timeout=45)
    except requests.RequestException as e:
        raise SourceError(f"Couldn't reach Goodreads: {e}")
    if r.status_code in (401, 403, 404):
        raise SourceError(NOT_SHARED if not key else "Goodreads didn't accept that RSS link. Copy it again from the shelf page.")
    if not r.ok:
        raise SourceError(f"Goodreads error {r.status_code}")
    return parse(r.text)


def read_shelves(cfg, reader: dict, session=None) -> tuple:
    link = reader.get("gr_profile", "")
    uid, key = user_id(link), feed_key(link)
    if not uid:
        raise SourceError("That doesn't look like a Goodreads link")
    to_read = _shelf(uid, "to-read", key, session)
    read = _shelf(uid, "read", key, session)[: 20 * cfg.read_pages] if cfg.unmonitor_read else []
    return to_read, read
