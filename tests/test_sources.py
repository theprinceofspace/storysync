from storysync import goodreads, hardcover, sources
from storysync.config import Config
from storysync.storygraph import StoryGraphError

import pytest

def test_goodreads_profile_links():
    assert goodreads.user_id("https://www.goodreads.com/user/show/4819394-janelle") == "4819394"
    assert goodreads.user_id("https://www.goodreads.com/review/list/4819394-janelle?shelf=read") == "4819394"
    assert goodreads.user_id("4819394") == "4819394"
    assert goodreads.user_id("https://www.goodreads.com/book/show/1") == ""


def test_goodreads_author_names():
    assert goodreads.flip_name("Weir, Andy") == "Andy Weir"
    assert goodreads.flip_name("Lawhon, Ariel *") == "Ariel Lawhon"
    assert goodreads.flip_name("Plato") == "Plato"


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
