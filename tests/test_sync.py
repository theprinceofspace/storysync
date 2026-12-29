from pathlib import Path

from storysync.config import Config
from storysync.storygraph import StoryGraphError
from storysync.sync import Sync


class FakeChaptarr:
    """Pretends to be Chaptarr: a catalog of books, some of them in the library."""

    def __init__(self, catalog):
        self.catalog = catalog          # list of lookup results
        self.calls = []

    def lookup(self, term):
        self.calls.append(("lookup", term))
        t = term.lower()
        return [b for b in self.catalog if b["foreignBookId"].lower() == t
                or b["title"].lower().split(":")[0] in t or (b.get("isbn") and b["isbn"] == term)]

    def defaults(self, media, override=""):
        return {"rootFolder": f"/{media}s", "qualityProfileId": 1, "metadataProfileId": 1}

    def set_monitored(self, ids, monitored):
        self.calls.append(("monitor", tuple(ids), monitored))

    def search(self, ids):
        self.calls.append(("search", tuple(ids)))

    def import_book(self, result, media, defaults, search):
        self.calls.append(("import", result["title"], media, search))
        return True

    def of(self, kind):
        return [c for c in self.calls if c[0] == kind]


def book(title, author, fid, audio=None, ebook=None):
    return {"title": title, "author": {"authorName": author, "foreignAuthorId": "a:" + author},
            "foreignBookId": fid, "localAudiobookBooks": audio or [], "localEbookBooks": ebook or []}


def sg(title, author, sg_id=None, isbn=None):
    return {"sg_id": sg_id or title.lower(), "title": title, "author": author, "isbn": isbn}


def make(to_read, read, catalog, **cfg):
    c = Config(data_dir=Path("/tmp/storysync-test"), **cfg)
    client = FakeChaptarr(catalog)
    data = {"books": {}, "last_run": None, "settings": {}}
    return Sync(c, client, data, shelves=lambda _cfg: (to_read, read)), client, data


def test_new_book_is_added_in_each_chosen_format_and_searched():
    s, ch, data = make([sg("Circe", "Madeline Miller")], [], [book("Circe", "Madeline Miller", "hc:1")])
    report = s.run()
    assert report["ok"]
    assert ch.of("import") == [("import", "Circe", "audiobook", True), ("import", "Circe", "ebook", True)]
    assert data["books"]["circe"]["foreignBookId"] == "hc:1"


def test_only_audiobooks_when_that_is_all_that_is_ticked():
    s, ch, _ = make([sg("Circe", "Madeline Miller")], [], [book("Circe", "Madeline Miller", "hc:1")],
                    media_types=["audiobook"])
    s.run()
    assert ch.of("import") == [("import", "Circe", "audiobook", True)]


def test_book_already_in_library_gets_monitored_and_searched():
    cat = [book("Dune: Deluxe Edition", "Frank Herbert", "hc:2",
                audio=[{"id": 10, "monitored": False}], ebook=[{"id": 11, "monitored": True}])]
    s, ch, _ = make([sg("Dune", "Frank Herbert")], [], cat)
    s.run()
    assert ch.of("monitor") == [("monitor", (10,), True)]
    assert ch.of("search") == [("search", (10,))]
    assert ch.of("import") == []


def test_no_search_when_turned_off():
    cat = [book("Dune", "Frank Herbert", "hc:2", audio=[{"id": 10, "monitored": False}], ebook=[{"id": 11, "monitored": False}])]
    s, ch, _ = make([sg("Dune", "Frank Herbert")], [], cat, search_on_monitor=False)
    s.run()
    assert ch.of("search") == []


def test_read_books_get_unmonitored_in_every_format():
    cat = [book("Circe", "Madeline Miller", "hc:1", audio=[{"id": 5, "monitored": True}], ebook=[{"id": 6, "monitored": True}])]
    s, ch, _ = make([], [sg("Circe", "Madeline Miller")], cat)
    s.run()
    assert ch.of("monitor") == [("monitor", (5, 6), False)]


def test_read_books_left_alone_when_turned_off():
    cat = [book("Circe", "Madeline Miller", "hc:1", audio=[{"id": 5, "monitored": True}])]
    s, ch, _ = make([], [sg("Circe", "Madeline Miller")], cat, unmonitor_read=False)
    s.run()
    assert ch.of("monitor") == []


def test_unmatched_books_are_listed_and_not_retried_too_soon():
    s, ch, data = make([sg("Some Obscure Zine", "Nobody")], [], [])
    report = s.run()
    assert report["unmatched"] == [{"title": "Some Obscure Zine", "author": "Nobody"}]
    lookups = len(ch.of("lookup"))
    s2 = Sync(s.cfg, ch, data, shelves=lambda _c: ([sg("Some Obscure Zine", "Nobody")], []))
    s2.run()
    assert len(ch.of("lookup")) == lookups      # waited instead of searching again


def test_matched_books_are_remembered():
    cat = [book("Circe", "Madeline Miller", "hc:1", audio=[{"id": 5, "monitored": True}], ebook=[{"id": 6, "monitored": True}])]
    s, ch, data = make([sg("Circe", "Madeline Miller")], [], cat)
    s.run()
    ch.calls.clear()
    Sync(s.cfg, ch, data, shelves=lambda _c: ([sg("Circe", "Madeline Miller")], [])).run()
    assert ch.of("lookup") == [("lookup", "hc:1")]   # straight to the known book


def test_storygraph_failure_changes_nothing():
    def broken(_cfg):
        raise StoryGraphError("StoryGraph showed a bot check page")
    s, ch, _ = make([], [], [book("Circe", "Madeline Miller", "hc:1")])
    s.shelves = broken
    report = s.run()
    assert not report["ok"] and "bot check" in report["error"]
    assert ch.calls == []


def test_wrong_author_is_never_added():
    s, ch, _ = make([sg("It", "Stephen King")], [], [book("It", "Someone Else", "hc:9")])
    s.run()
    assert ch.of("import") == []
