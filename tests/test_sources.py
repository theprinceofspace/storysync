from storysync import goodreads, hardcover, sources
from storysync.config import Config
from storysync.storygraph import StoryGraphError

import pytest

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Jeff's bookshelf: to-read</title>
<item><title>Project Hail Mary</title><book_id>54493401</book_id><author_name>Andy Weir</author_name>
<isbn>0593135202</isbn><isbn13>9780593135204</isbn13></item>
<item><title><![CDATA[Circe]]></title><book_id>35959740</book_id><author_name>Madeline Miller</author_name><isbn></isbn></item>
</channel></rss>"""


def test_goodreads_profile_links():
    assert goodreads.user_id("https://www.goodreads.com/user/show/152185079-sadman-hossain") == "152185079"
    assert goodreads.user_id("https://www.goodreads.com/review/list/152185079-sadman?shelf=read") == "152185079"
    assert goodreads.user_id("152185079") == "152185079"
    assert goodreads.user_id("https://www.goodreads.com/book/show/1") == ""


def test_goodreads_feed():
    books = goodreads.parse(RSS)
    assert [b["title"] for b in books] == ["Project Hail Mary", "Circe"]
    assert books[0] == {"sg_id": "gr:54493401", "title": "Project Hail Mary", "author": "Andy Weir",
                        "isbn": "9780593135204", "exact": ["gr-ed:54493401"]}
    assert books[1]["isbn"] is None


def test_goodreads_private_profile_message():
    class Resp:
        status_code, ok, text = 200, True, "<html>sign in</html>"
    class S:
        def get(self, *a, **k):
            return Resp()
    with pytest.raises(StoryGraphError, match="public"):
        goodreads.read_shelves(Config(), {"gr_profile": "123"}, session=S())


class FakeHardcover:
    def __init__(self, status=200, body=None):
        self.status, self.body, self.sent = status, body, []

    def post(self, url, json, headers, timeout):
        self.sent.append((json["variables"]["status"], headers["Authorization"]))
        fake = self
        class R:
            status_code = fake.status
            ok = fake.status < 400
            def json(self):
                return fake.body or {"data": {"me": [{"user_books": [
                    {"book": {"id": 427404, "title": "Dune", "contributions": [{"author": {"name": "Frank Herbert"}}]}}]}]}}
        return R()


def test_hardcover_lists_and_token_forms():
    s = FakeHardcover()
    to_read, read = hardcover.read_shelves(Config(), {"hc_token": "Bearer abc"}, session=s)
    assert to_read == [{"sg_id": "hc:427404", "title": "Dune", "author": "Frank Herbert", "isbn": None, "exact": ["hc:427404"]}]
    assert [x[0] for x in s.sent] == [1, 3] and all(x[1] == "Bearer abc" for x in s.sent)
    hardcover.read_shelves(Config(), {"hc_token": "abc"}, session=s)
    assert s.sent[-1][1] == "Bearer abc"


def test_hardcover_bad_token():
    with pytest.raises(StoryGraphError, match="token"):
        hardcover.read_shelves(Config(), {"hc_token": "x"}, session=FakeHardcover(status=401))
    with pytest.raises(StoryGraphError, match="token"):
        hardcover.read_shelves(Config(), {"hc_token": "x"}, session=FakeHardcover(body={"errors": [{"message": "Could not verify JWT"}]}))


def test_missing_fields_per_service():
    assert sources.missing({"service": "goodreads", "gr_profile": "nope"}) == ["Goodreads profile link"]
    assert sources.missing({"service": "hardcover"}) == ["Hardcover API token"]
    assert sources.missing({"sg_username": "j", "sg_email": "e"}) == ["StoryGraph password"]


def test_goodreads_rss_link_key_is_used():
    link = "https://www.goodreads.com/review/list_rss/4819394?key=AbC123xyz&shelf=to-read"
    assert goodreads.user_id(link) == "4819394" and goodreads.feed_key(link) == "AbC123xyz"
    sent = []
    class Resp:
        status_code, ok, text = 200, True, RSS
    class S:
        def get(self, url, params, headers, timeout):
            sent.append((url, dict(params)))
            return Resp()
    to_read, read = goodreads.read_shelves(Config(), {"gr_profile": link}, session=S())
    assert len(to_read) == 2
    assert sent[0] == ("https://www.goodreads.com/review/list_rss/4819394", {"shelf": "to-read", "key": "AbC123xyz"})
    assert sent[1][1] == {"shelf": "read", "key": "AbC123xyz"}


def test_goodreads_not_found_explains_the_rss_link():
    class Resp:
        status_code, ok, text = 404, False, ""
    class S:
        def get(self, *a, **k):
            return Resp()
    with pytest.raises(StoryGraphError, match="RSS link"):
        goodreads.read_shelves(Config(), {"gr_profile": "https://www.goodreads.com/user/show/4819394-janelle"}, session=S())
