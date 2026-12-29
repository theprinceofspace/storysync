"""Talk to Chaptarr through its API. StorySync never touches Chaptarr's database."""

import logging
import time

import requests

log = logging.getLogger(__name__)


class ChaptarrError(Exception):
    pass


class ChaptarrPreparing(Exception):
    """Chaptarr accepted the request but is still fetching the book's details. It adds the book itself."""


class Chaptarr:
    def __init__(self, url: str, api_key: str, dry_run: bool = False):
        self.url = url.rstrip("/")
        self.dry_run = dry_run
        self.session = requests.Session()
        self.session.headers.update({"X-Api-Key": api_key, "Content-Type": "application/json"})

    # ------------------------------------------------------------------ basics
    def _call(self, method: str, path: str, *, params=None, body=None, timeout=60, tries=3):
        last = None
        for attempt in range(1, tries + 1):
            try:
                r = self.session.request(method, f"{self.url}/api/v1{path}", params=params, json=body, timeout=timeout)
                if r.status_code in (401, 403):
                    raise ChaptarrError("Chaptarr refused the API key. Check CHAPTARR_API_KEY.")
                if r.status_code >= 500 and attempt < tries:
                    last = ChaptarrError(f"Chaptarr error {r.status_code}")
                    time.sleep(2 * attempt)
                    continue
                return r
            except requests.RequestException as e:
                last = e
                time.sleep(2 * attempt)
        raise ChaptarrError(f"Couldn't reach Chaptarr at {self.url}: {last}")

    def _json(self, method, path, **kw):
        r = self._call(method, path, **kw)
        if not r.ok:
            raise ChaptarrError(f"{method} {path} failed ({r.status_code}): {r.text[:200]}")
        return r.json() if r.content else None

    def check(self) -> str:
        status = self._json("GET", "/system/status")
        return status.get("version", "unknown") if isinstance(status, dict) else "unknown"

    # ------------------------------------------------------------------ defaults
    def defaults(self, media_type: str, override_path: str = "") -> dict:
        """Root folder and profiles to use for new books of this media type, taken from
        Chaptarr's own default root folder for that type."""
        roots = self._json("GET", "/rootfolder") or []
        flag = "isEffectiveDefaultAudiobook" if media_type == "audiobook" else "isEffectiveDefaultEbook"
        root = None
        if override_path:
            root = next((r for r in roots if r.get("path", "").rstrip("/") == override_path.rstrip("/")), None)
            if not root:
                raise ChaptarrError(f"No Chaptarr root folder at {override_path}")
        root = root or next((r for r in roots if r.get(flag)), None)
        root = root or next((r for r in roots if (r.get(media_type) or {}).get("qualityProfileId")), None)
        if not root:
            raise ChaptarrError(f"Chaptarr has no root folder set up for {media_type}s")
        settings = root.get(media_type) or {}
        quality = settings.get("qualityProfileId") or self._first_id("/qualityprofile")
        metadata = settings.get("metadataProfileId") or self._first_id("/metadataprofile")
        return {"rootFolder": root["path"], "qualityProfileId": quality, "metadataProfileId": metadata}

    def _first_id(self, path):
        items = self._json("GET", path) or []
        if not items:
            raise ChaptarrError(f"Chaptarr has no {path.strip('/')}")
        return items[0]["id"]

    # ------------------------------------------------------------------ books
    def lookup(self, term: str) -> list:
        r = self._call("GET", "/book/lookup", params={"term": term}, timeout=90)
        if r.status_code in (400, 404):
            return []
        if not r.ok:
            raise ChaptarrError(f"Book search failed ({r.status_code})")
        return r.json() or []

    def books(self, ids: list) -> list:
        if not ids:
            return []
        out = []
        for i in range(0, len(ids), 50):
            out += self._json("GET", "/book", params=[("bookIds", x) for x in ids[i:i + 50]]) or []
        return out

    def set_monitored(self, ids: list, monitored: bool):
        if not ids:
            return
        if self.dry_run:
            log.info(f"  [dry run] would set monitored={monitored} on books {ids}")
            return
        self._json("PUT", "/book/monitor", body={"bookIds": ids, "monitored": monitored})

    def search(self, ids: list):
        if not ids:
            return
        if self.dry_run:
            log.info(f"  [dry run] would search for books {ids}")
            return
        self._json("POST", "/command", body={"name": "BookSearch", "bookIds": ids})

    def import_book(self, result: dict, media_type: str, defaults: dict, search: bool) -> bool:
        """Add a book (and its author, if new) to Chaptarr, monitoring only this book."""
        author = result.get("author") or {}
        body = {
            "foreignBookId": result.get("foreignBookId"),
            "foreignAuthorId": author.get("foreignAuthorId"),
            "authorName": author.get("authorName"),
            "foreignEditionId": None,
            "mediaType": media_type,
            **defaults,
            "authorMonitoring": {
                "monitor": "specificBook",
                f"{media_type}Monitored": True,
                f"{media_type}MonitorNewItems": "none",
                "searchForMissing": search,
            },
        }
        if not body["foreignBookId"] or not body["foreignAuthorId"]:
            raise ChaptarrError("search result is missing its book or author ID")
        if self.dry_run:
            log.info(f"  [dry run] would add '{result.get('title')}' as {media_type}")
            return True
        r = self._call("POST", "/book/import", body=body, timeout=120, tries=1)
        if r.status_code == 409:
            log.warning(f"  Chaptarr found more than one match for '{result.get('title')}', skipping")
            return False
        if not r.ok:
            text = r.text.lower()
            if "being prepared" in text or "saved your request" in text:
                raise ChaptarrPreparing()
            raise ChaptarrError(f"Adding '{result.get('title')}' failed ({r.status_code}): {r.text[:200]}")
        return True
