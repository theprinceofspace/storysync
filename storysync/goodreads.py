"""Read Goodreads shelves through Goodreads' public RSS feeds. No sign-in needed, but the
profile has to be public. Each feed holds the 100 books most recently added to that shelf."""

import re
import xml.etree.ElementTree as ET

import requests

from .storygraph import StoryGraphError as SourceError

BASE = "https://www.goodreads.com"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def user_id(profile: str) -> str:
    """Accepts a profile link, a shelf link, or just the number."""
    m = re.search(r"/(?:user/show|review/list(?:_rss)?)/(\d+)", profile or "") or re.fullmatch(r"\s*(\d+)\S*\s*", profile or "")
    return m.group(1) if m else ""


def _text(item, tag):
    el = item.find(tag)
    return (el.text or "").strip() if el is not None and el.text else ""


def parse(xml_text: str) -> list:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise SourceError("Goodreads sent something that isn't a shelf feed. Is the profile public?")
    if root.tag != "rss" or root.find("channel") is None:
        raise SourceError("Goodreads sent something that isn't a shelf feed. Is the profile public?")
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


def _shelf(uid: str, shelf: str, session=None) -> list:
    http = session or requests
    try:
        r = http.get(f"{BASE}/review/list_rss/{uid}", params={"shelf": shelf}, headers={"User-Agent": UA}, timeout=45)
    except requests.RequestException as e:
        raise SourceError(f"Couldn't reach Goodreads: {e}")
    if r.status_code == 404:
        raise SourceError("Goodreads doesn't know that profile. Check the profile link.")
    if r.status_code in (401, 403):
        raise SourceError("Goodreads refused the request. The profile may be private.")
    if not r.ok:
        raise SourceError(f"Goodreads error {r.status_code}")
    return parse(r.text)


def read_shelves(cfg, reader: dict, session=None) -> tuple:
    uid = user_id(reader.get("gr_profile", ""))
    if not uid:
        raise SourceError("That doesn't look like a Goodreads profile link")
    to_read = _shelf(uid, "to-read", session)
    read = _shelf(uid, "read", session)[: 20 * cfg.read_pages] if cfg.unmonitor_read else []
    return to_read, read
