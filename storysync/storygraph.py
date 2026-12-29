"""Read your To Read and Read shelves from StoryGraph.

StoryGraph has no API, so this signs in with a headless browser and reads the shelf pages,
the same pages you see. It reads only your own shelves, slowly, a few times a day.
"""

import logging
import time

log = logging.getLogger(__name__)

BASE = "https://app.thestorygraph.com"
PAGE_TRIES = 3
MAX_TO_READ_PAGES = 50   # safety stop


class StoryGraphError(Exception):
    """StoryGraph couldn't be read this time. Nothing gets changed in Chaptarr."""


def _extract(pane):
    title_el = pane.query_selector(".book-title-author-and-series h3 a")
    title = title_el.inner_text().strip() if title_el else ""
    if not title:
        return None
    href = title_el.get_attribute("href") or ""
    sg_id = href.split("/books/")[-1].strip("/") if "/books/" in href else None
    author_el = pane.query_selector(".book-title-author-and-series h3 p a")
    author = author_el.inner_text().strip() if author_el else ""
    isbn = None
    first = pane.query_selector(".edition-info p")
    if first:
        text = first.inner_text().strip()
        if ":" in text and "isbn" in text.lower():
            digits = "".join(ch for ch in text.split(":", 1)[1] if ch.isdigit() or ch in "Xx")
            if len(digits) in (10, 13):
                isbn = digits.upper()
    return {"sg_id": sg_id or title.lower(), "title": title, "author": author, "isbn": isbn}


def _blocked(page) -> bool:
    title = (page.title() or "").lower()
    return "just a moment" in title or "attention required" in title


def _signed_out(page) -> bool:
    return "sign_in" in page.url


def _load_shelf_page(page, url: str) -> list:
    """Load one shelf page and return its books. Retries a page that loads badly."""
    last_error = None
    for attempt in range(1, PAGE_TRIES + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            if _signed_out(page):
                raise StoryGraphError("signed out")
            if _blocked(page):
                raise StoryGraphError("StoryGraph showed a bot check page")
            try:
                page.wait_for_selector(".book-pane", timeout=20000)
            except Exception:
                # No books showed up. An empty page after the content area loaded is an empty shelf.
                page.wait_for_load_state("networkidle", timeout=15000)
                if page.query_selector(".book-pane"):
                    pass
                elif page.query_selector("main, #main, .container"):
                    return []
                else:
                    raise StoryGraphError("the shelf page didn't finish loading")
            page.wait_for_timeout(800)   # let late books render
            books = [b for b in (_extract(p) for p in page.query_selector_all(".book-pane")) if b]
            return books
        except StoryGraphError as e:
            if str(e) == "signed out":
                raise
            last_error = e
        except Exception as e:
            last_error = e
        log.info(f"  Page didn't load cleanly (try {attempt} of {PAGE_TRIES}): {last_error}")
        time.sleep(3 * attempt)
    raise StoryGraphError(f"couldn't read {url}: {last_error}")


def _sign_in(page, reader):
    log.info(f"Signing in to StoryGraph as {reader.get('name') or reader['sg_username']}...")
    page.goto(f"{BASE}/users/sign_in", wait_until="domcontentloaded", timeout=45000)
    if _blocked(page):
        raise StoryGraphError("StoryGraph showed a bot check on the sign-in page. Try again later.")
    page.wait_for_selector('input[name="user[email]"]', timeout=20000)
    page.fill('input[name="user[email]"]', reader["sg_email"])
    page.fill('input[name="user[password]"]', reader["sg_password"])
    page.click('button[type="submit"]')
    try:
        page.wait_for_function("() => !location.href.includes('sign_in')", timeout=30000)
    except Exception:
        raise StoryGraphError("StoryGraph didn't accept the sign-in. Check the email and password.")
    log.info("Signed in.")


def _read_shelf(page, username: str, shelf: str, max_pages: int) -> list:
    books, seen = [], set()
    for page_num in range(1, max_pages + 1):
        if shelf == "to-read":
            url = f"{BASE}/to-read/{username}?page={page_num}"
        else:
            url = f"{BASE}/books-read/{username}?page={page_num}"
        found = _load_shelf_page(page, url)
        new = [b for b in found if b["sg_id"] not in seen]
        if not new:
            break
        for b in new:
            seen.add(b["sg_id"])
            books.append(b)
        if not page.query_selector("a[rel='next']"):
            break
        time.sleep(1.5)
    return books


def username(link: str) -> str:
    """Accepts a profile link like app.thestorygraph.com/profile/jeff, or just the name."""
    link = (link or "").strip().split("?")[0].rstrip("/")
    return link.split("/")[-1] if link else ""


def read_shelves(cfg, reader: dict) -> tuple:
    """Return this reader's (to_read, read). Raises StoryGraphError if either shelf can't be read fully."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            session_file = cfg.session_file(reader)
            state = str(session_file) if session_file.exists() else None
            context = browser.new_context(storage_state=state)
            page = context.new_page()
            name = username(reader.get("sg_username", ""))
            can_sign_in = bool(reader.get("sg_email") and reader.get("sg_password"))
            for attempt in (1, 2):
                try:
                    if attempt == 2 or (state is None and can_sign_in):
                        _sign_in(page, reader)
                    to_read = _read_shelf(page, name, "to-read", MAX_TO_READ_PAGES)
                    read = _read_shelf(page, name, "read", cfg.read_pages) if cfg.unmonitor_read else []
                    break
                except StoryGraphError as e:
                    if str(e) == "signed out" and attempt == 1 and can_sign_in:
                        log.info("StoryGraph needs a sign-in, signing in.")
                        continue
                    if str(e) == "signed out":
                        raise StoryGraphError("StoryGraph only shows these shelves when signed in. "
                                              "Add the StoryGraph email and password for this reader.")
                    raise
            session_file.parent.mkdir(parents=True, exist_ok=True)
            context.storage_state(path=str(session_file))
            session_file.chmod(0o600)
            return to_read, read
        finally:
            browser.close()   # always, so failed runs never leave browsers behind
