"""One sync: read StoryGraph, then bring Chaptarr in line.

To Read  -> each chosen format (audiobook, ebook) is monitored in Chaptarr, added first if
            it isn't there yet, and searched for. Every reader's To Read shelf counts.
Read     -> matching copies in Chaptarr are unmonitored, unless the book is still on someone
            else's To Read shelf. If any reader's shelves couldn't be read, nothing is unmonitored.

Books that can't be matched are listed on the status page and tried again later.
"""

import logging

from . import matching, sources, state as st, storygraph
from .chaptarr import ChaptarrError

log = logging.getLogger(__name__)
MEDIA = ("audiobook", "ebook")


def _search_terms(book: dict) -> list:
    terms = []
    if book.get("isbn"):
        terms.append(book["isbn"])
    if book.get("author"):
        terms.append(f"{book['title']} {book['author']}")
    terms.append(book["title"])
    main = book["title"].split(":")[0].strip()
    if main != book["title"] and book.get("author"):
        terms.append(f"{main} {book['author']}")
    return terms


def local_copies(results: list, media: str) -> list:
    """Books already in the Chaptarr library for this format: [{'id', 'monitored'}]."""
    found = {}
    for r in results:
        for copy in r.get(f"local{media.capitalize()}Books") or []:
            if copy.get("id"):
                found[copy["id"]] = bool(copy.get("monitored"))
        if r.get("id") and (r.get("mediaType") or "").lower() == media:
            found[r["id"]] = bool(r.get(f"{media}Monitored") if r.get(f"{media}Monitored") is not None else r.get("monitored"))
    return [{"id": i, "monitored": m} for i, m in found.items()]


class Sync:
    def __init__(self, cfg, client, data: dict, shelves=None):
        self.cfg, self.client, self.data = cfg, client, data
        self.shelves = shelves or sources.read_shelves
        self.report = {"added": [], "monitored": [], "unmonitored": [], "unmatched": [], "errors": []}

    # ---------------------------------------------------------------- matching
    def resolve(self, book: dict):
        """Find this StoryGraph book in Chaptarr. Returns (match, all results) or (None, [])."""
        entry = self.data["books"].setdefault(book["sg_id"], {})
        entry.update(title=book["title"], author=book.get("author", ""))
        known = entry.get("foreignBookId")
        if known:
            results = self.client.lookup(known)
            match = next((r for r in results if r.get("foreignBookId") == known), results[0] if results else None)
            if match:
                return match, results
        elif entry.get("status") == "unmatched" and st.hours_since(entry.get("last_tried")) < self.cfg.retry_unmatched_hours:
            return None, []
        entry["last_tried"] = st.now()
        # Goodreads and Hardcover give IDs Chaptarr understands, so try those first.
        for term in book.get("exact") or []:
            results = self.client.lookup(term)
            match = next((r for r in results if matching.authors_match(book.get("author", ""), (r.get("author") or {}).get("authorName", ""))
                          or matching.title_score(book["title"], r.get("title", "")) >= 0.7), None)
            if match:
                entry.update(status="matched", foreignBookId=match.get("foreignBookId"),
                             matched_title=match.get("title"), reason=None)
                same = [r for r in results if r.get("foreignBookId") == match.get("foreignBookId")]
                return match, same or [match]
        for term in _search_terms(book):
            results = self.client.lookup(term)
            match = matching.best_match(book, results)
            if match:
                entry.update(status="matched", foreignBookId=match.get("foreignBookId"),
                             matched_title=match.get("title"), reason=None)
                same = [r for r in results if r.get("foreignBookId") == match.get("foreignBookId")]
                return match, same or [match]
        entry.update(status="unmatched", reason="No confident match in Chaptarr's book search")
        return None, []

    # ---------------------------------------------------------------- shelves
    def want(self, book: dict, defaults: dict, who: list):
        match, results = self.resolve(book)
        if not match:
            self.report["unmatched"].append({"title": book["title"], "author": book.get("author", ""), "who": who})
            return None
        label = f"'{book['title']}'"
        for_whom = f" for {', '.join(who)}" if len(self.cfg.readers) > 1 else ""
        for media in self.cfg.media_types:
            copies = local_copies(results, media)
            if copies:
                todo = [c["id"] for c in copies if not c["monitored"]]
                if todo:
                    self.client.set_monitored(todo, True)
                    if self.cfg.search_on_monitor:
                        self.client.search(todo)
                    self.report["monitored"].append(f"{book['title']} ({media}){for_whom}")
                    log.info(f"  {'Would monitor' if self.cfg.dry_run else 'Monitored'} {label} as {media}")
            else:
                if self.client.import_book(match, media, defaults[media], self.cfg.search_on_monitor):
                    self.report["added"].append(f"{book['title']} ({media}){for_whom}")
                    log.info(f"  {'Would add' if self.cfg.dry_run else 'Added'} {label} as {media}")
        return match.get("foreignBookId")

    def finished(self, book: dict, still_wanted: set):
        match, results = self.resolve(book)
        if not match or match.get("foreignBookId") in still_wanted:
            return
        ids = [c["id"] for media in MEDIA for c in local_copies(results, media) if c["monitored"]]
        if ids:
            self.client.set_monitored(ids, False)
            self.report["unmonitored"].append(book["title"])
            log.info(f"  {'Would unmonitor' if self.cfg.dry_run else 'Unmonitored'} '{book['title']}' (read)")

    # ---------------------------------------------------------------- run
    def run(self) -> dict:
        started = st.now()
        ok, error = True, None
        try:
            if not self.cfg.readers:
                raise ChaptarrError("No readers are set up yet")
            wanted, finished, failed = {}, {}, []
            for reader in self.cfg.readers:
                name = reader.get("name") or reader.get("sg_username") or "A reader"
                where = sources.SERVICES.get(sources.service(reader), "shelves")
                try:
                    to_read, read = self.shelves(self.cfg, reader)
                except storygraph.StoryGraphError as e:
                    failed.append(name)
                    self.report["errors"].append(f"Couldn't read {name}'s {where}: {e}")
                    log.warning(f"Couldn't read {name}'s {where}: {e}")
                    continue
                log.info(f"{name}: {len(to_read)} to read, {len(read)} recently read")
                for b in to_read:
                    wanted.setdefault(b["sg_id"], (b, []))[1].append(name)
                for b in read:
                    finished.setdefault(b["sg_id"], b)
            if len(failed) == len(self.cfg.readers):
                raise storygraph.StoryGraphError(self.report["errors"][-1].split(": ", 1)[-1])
            defaults = {m: self.client.defaults(m, getattr(self.cfg, f"{m}_root_folder")) for m in self.cfg.media_types}
            still_wanted = set()
            for book, who in wanted.values():
                try:
                    fid = self.want(book, defaults, who)
                    if fid:
                        still_wanted.add(fid)
                except ChaptarrError as e:
                    self.report["errors"].append(f"{book['title']}: {e}")
                    log.warning(f"  {book['title']}: {e}")
            if self.cfg.unmonitor_read and failed:
                log.info("Skipping unmonitoring this time, since not every reader's shelves could be read.")
            elif self.cfg.unmonitor_read:
                for sg_id, book in finished.items():
                    if sg_id in wanted:
                        continue
                    try:
                        self.finished(book, still_wanted)
                    except ChaptarrError as e:
                        self.report["errors"].append(f"{book['title']}: {e}")
        except (storygraph.StoryGraphError, ChaptarrError) as e:
            ok, error = False, str(e)
            log.error(f"Sync stopped: {e}")
        except Exception as e:
            ok, error = False, f"Unexpected error: {e}"
            log.exception("Sync stopped by an unexpected error")
        self.data["last_run"] = {"started": started, "finished": st.now(), "ok": ok, "error": error,
                                 "dry_run": self.cfg.dry_run, **self.report}
        log.info(f"{'Dry run' if self.cfg.dry_run else 'Sync'} {'finished' if ok else 'stopped'}: {len(self.report['added'])} added, "
                 f"{len(self.report['monitored'])} monitored, {len(self.report['unmonitored'])} unmonitored, "
                 f"{len(self.report['unmatched'])} unmatched")
        return self.data["last_run"]
