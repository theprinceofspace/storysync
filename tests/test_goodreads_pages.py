"""Run the real Goodreads reader against fake shelf pages served locally."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest.importorskip("playwright.sync_api")

from storysync import goodreads
from storysync.config import Config
from storysync.storygraph import StoryGraphError


def row(book_id, title, author, isbn13=""):
    return (f'<tr class="bookalike review"><td class="field title"><div class="value">'
            f'<a href="/book/show/{book_id}-x" title="{title}">{title}</a></div></td>'
            f'<td class="field author"><div class="value"><a href="/author/show/1">{author}</a> *</div></td>'
            f'<td class="field isbn13"><div class="value">{isbn13}</div></td></tr>')


TO_READ = row(1, "The Pirate Queen", "Lawhon, Ariel", "9780385548595") + row(2, "The Calamity Club", "Stockett, Kathryn")
READ = row(3, "Circe", "Miller, Madeline")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if "/review/list/111" in self.path:
            rows = TO_READ if "shelf=to-read" in self.path and "page=1&" in self.path else (READ if "shelf=read" in self.path else "")
            body = f'<html><body><table id="books"><tbody id="booksBody">{rows}</tbody></table></body></html>'
        elif "/review/list/222" in self.path:
            body = "<html><body><p>This profile is private. Only friends can see it.</p></body></html>"
        else:
            body = "<html><body>Sorry you couldn't get to where you wanted to go.</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def site(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(goodreads, "BASE", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setattr(goodreads.time, "sleep", lambda s: None)
    yield
    srv.shutdown()


def run(profile):
    try:
        return goodreads.read_shelves(Config(), {"gr_profile": profile})
    except Exception as e:
        if "Executable doesn't exist" in str(e):
            pytest.skip("Playwright browser not installed")
        raise


def test_reads_public_shelves(site):
    to_read, read = run("https://www.goodreads.com/user/show/111-janelle")
    assert [b["title"] for b in to_read] == ["The Pirate Queen", "The Calamity Club"]
    assert to_read[0] == {"sg_id": "gr:1", "title": "The Pirate Queen", "author": "Ariel Lawhon",
                          "isbn": "9780385548595", "exact": ["gr-ed:1"]}
    assert [b["title"] for b in read] == ["Circe"] and read[0]["author"] == "Madeline Miller"


def test_private_profile_explained(site):
    with pytest.raises(StoryGraphError, match="Anyone"):
        run("222")
