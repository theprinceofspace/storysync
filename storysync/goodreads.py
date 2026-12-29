"""Read Goodreads shelves from the shelf pages of a public profile. No sign-in needed.

Goodreads retired its shelf RSS feeds, so StorySync reads the same shelf pages you see,
with a headless browser, a few times a day. The profile has to be visible to "Anyone"
(Goodreads: Account settings, Privacy).
"""

import logging
import re
import time

from .storygraph import StoryGraphError as SourceError

log = logging.getLogger(__name__)

BASE = "https://www.goodreads.com"
PAGE_TRIES = 3
MAX_PAGES = 30          # 30 pages x 100 books
PER_PAGE = 100


def user_id(profile: str) -> str:
    """Accepts a profile link, a shelf link, or just the number."""
    m = re.search(r"/(?:user/show|review/list(?:_rss)?)/(\d+)", profile or "") or re.fullmatch(r"\s*(\d+)\S*\s*", profile or "")
    return m.group(1) if m else ""


def flip_name(name: str) -> str:
    """Goodreads lists authors as 'Weir, Andy'. Turn that into 'Andy Weir'."""
    name = " ".join((name or "").split()).rstrip("*").strip()
    if name.count(",") == 1:
        last, first = [p.strip() for p in name.split(",")]
        if first and last:
            return f"{first} {last}"
    return name


def _row(row):
    link = row.query_selector("td.field.title a[href*='/book/show/']")
    if not link:
        return None
    title = (link.get_attribute("title") or link.inner_text() or "").strip()
    title = re.sub(r"\s+", " ", title)
    href = link.get_attribute("href") or ""
    m = re.search(r"/book/show/(\d+)", href)
    book_id = m.group(1) if m else None
    author_el = row.query_selector("td.field.author a")
    author = flip_name(author_el.inner_text()) if author_el else ""
    isbn = None
    for cls in ("isbn13", "isbn"):
        el = row.query_selector(f"td.field.{cls} .value")
        digits = "".join(ch for ch in (el.inner_text() if el else "") if ch.isdigit() or ch in "Xx").upper()
        if len(digits) in (10, 13):
            isbn = digits
            break
    if not title:
        return None
    return {"sg_id": f"gr:{book_id or title.lower()}", "title": title, "author": author, "isbn": isbn,
            "exact": [f"gr-ed:{book_id}"] if book_id else []}


def _diagnose(page, debug_dir):
    """Describe what the browser got instead of a shelf, and keep a screenshot."""
    try:
        title = page.title()
        text = " ".join((page.inner_text("body") or "").split())[:200]
    except Exception:
        title, text = "?", ""
    shot = ""
    if debug_dir:
        try:
            debug_dir.mkdir(parents=True, exist_ok=True)
            path = debug_dir / "goodreads-last-failure.png"
            page.screenshot(path=str(path), full_page=False)
            shot = f" Screenshot saved to data/debug/{path.name}."
        except Exception:
            pass
    return f'Got a page titled "{title}" instead: "{text}".{shot}'


def _load(page, url, debug_dir=None):
    last = None
    for attempt in range(1, PAGE_TRIES + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            if "sign_in" in page.url or "/user/sign_in" in page.url:
                raise SourceError("Goodreads asked to sign in. Set the profile to visible to Anyone "
                                  "(Goodreads: Account settings, Privacy).")
            try:
                page.wait_for_selector("#booksBody, table#books", timeout=20000)
            except Exception:
                text = (page.content() or "").lower()
                detail = _diagnose(page, debug_dir)
                if "this profile is private" in text or "only friends" in text or "is private" in text:
                    raise SourceError("This Goodreads profile isn't public. Set it to visible to Anyone "
                                      f"(Goodreads: Account settings, Privacy). {detail}")
                if "couldn't get to where you wanted" in text or "page not found" in text:
                    raise SourceError(f"Goodreads doesn't know that profile. Check the profile link. {detail}")
                raise SourceError(f"the shelf page didn't finish loading. {detail}")
            page.wait_for_timeout(600)
            return [b for b in (_row(r) for r in page.query_selector_all("#booksBody tr, table#books tr.bookalike")) if b]
        except SourceError as e:
            if "didn't finish loading" not in str(e):
                raise
            log.info(f"  {e}")
            last = e
        except Exception as e:
            last = e
        log.info(f"  Goodreads page didn't load cleanly (try {attempt} of {PAGE_TRIES}): {last}")
        time.sleep(3 * attempt)
    raise SourceError(f"couldn't read {url}: {last}")


def _shelf(page, uid: str, shelf: str, max_pages: int, debug_dir=None) -> list:
    books, seen = [], set()
    extra = "&sort=date_read&order=d" if shelf == "read" else "&sort=date_added&order=d"
    for n in range(1, max_pages + 1):
        found = _load(page, f"{BASE}/review/list/{uid}?shelf={shelf}&per_page={PER_PAGE}&page={n}{extra}", debug_dir)
        new = [b for b in found if b["sg_id"] not in seen]
        if not new:
            break
        for b in new:
            seen.add(b["sg_id"])
            books.append(b)
        if len(found) < PER_PAGE:
            break
        time.sleep(1.5)
    return books


def read_shelves(cfg, reader: dict) -> tuple:
    uid = user_id(reader.get("gr_profile", ""))
    if not uid:
        raise SourceError("That doesn't look like a Goodreads profile link")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131.0.0.0 Safari/537.36",
                viewport={"width": 1280, "height": 900}, locale="en-US")
            page = context.new_page()
            debug_dir = cfg.data_dir / "debug"
            to_read = _shelf(page, uid, "to-read", MAX_PAGES, debug_dir)
            read = _shelf(page, uid, "read", 1, debug_dir)[: 20 * cfg.read_pages] if cfg.unmonitor_read else []
            return to_read, read
        finally:
            browser.close()
