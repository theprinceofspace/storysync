"""Run the real StoryGraph reader against fake shelf pages served locally."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pw = pytest.importorskip("playwright.sync_api")

from storysync import storygraph
from storysync.config import Config


def pane(title, author, sg_id, isbn=None):
    ed = f'<div class="edition-info"><p><span>ISBN/UID:</span> {isbn}</p></div>' if isbn else ""
    return (f'<div class="book-pane"><div class="book-title-author-and-series"><h3>'
            f'<a href="/books/{sg_id}">{title}</a><p><a href="/authors/x">{author}</a></p></h3></div>{ed}</div>')


PAGES = {
    "/to-read/jeff?page=1": pane("Circe", "Madeline Miller", "c1", "978-0-316-55634-7") + pane("Dune", "Frank Herbert", "d1")
                            + '<a rel="next" href="?page=2">next</a>',
    "/to-read/jeff?page=2": pane("Piranesi", "Susanna Clarke", "p1"),
    "/books-read/jeff?page=1": pane("The Hobbit", "J.R.R. Tolkien", "h1"),
}
FLAKY = {"count": 0}
READER = {"id": "r1", "name": "Jeff", "sg_email": "x", "sg_password": "y", "sg_username": "jeff"}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/to-read/jeff?page=2" and FLAKY["count"] == 0:
            FLAKY["count"] += 1          # first load of page 2 comes back broken
            body = "<html><body>loading</body></html>"
        else:
            body = f"<html><head><title>StoryGraph</title></head><body><main>{PAGES.get(self.path, '')}</main></body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def site(monkeypatch, tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(storygraph, "BASE", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setattr(storygraph.time, "sleep", lambda s: None)
    # a saved session, so no sign-in step is needed
    (tmp_path / "sessions").mkdir()
    (tmp_path / "sessions" / "r1.json").write_text('{"cookies": [], "origins": []}')
    yield Config(data_dir=tmp_path)
    srv.shutdown()


def test_reads_both_shelves_across_pages(site):
    try:
        to_read, read = storygraph.read_shelves(site, READER)
    except Exception as e:
        if "Executable doesn't exist" in str(e):
            pytest.skip("Playwright browser not installed")
        raise
    assert [b["title"] for b in to_read] == ["Circe", "Dune", "Piranesi"]   # page 2 retried after a bad load
    assert to_read[0]["isbn"] == "9780316556347" and to_read[1]["isbn"] is None
    assert to_read[0]["sg_id"] == "c1" and to_read[0]["author"] == "Madeline Miller"
    assert [b["title"] for b in read] == ["The Hobbit"]
    assert (site.data_dir / "sessions" / "r1.json").exists()


def test_reads_without_signing_in_when_allowed(site, tmp_path):
    (site.data_dir / "sessions" / "r1.json").unlink()
    profile_only = {"id": "r1", "name": "Jeff", "sg_username": "https://app.thestorygraph.com/profile/jeff"}
    try:
        to_read, _ = storygraph.read_shelves(site, profile_only)
    except Exception as e:
        if "Executable doesn't exist" in str(e):
            pytest.skip("Playwright browser not installed")
        raise
    assert [b["title"] for b in to_read][:2] == ["Circe", "Dune"]


def test_profile_links():
    assert storygraph.username("https://app.thestorygraph.com/profile/princeofspace") == "princeofspace"
    assert storygraph.username("https://app.thestorygraph.com/profile/princeofspace/") == "princeofspace"
    assert storygraph.username("princeofspace") == "princeofspace"
