"""Read Hardcover's Want to Read and Read lists through its API, with a personal token
(Hardcover: Settings, API). Hardcover book IDs are the same ones Chaptarr uses."""

import requests

from .storygraph import StoryGraphError as SourceError

URL = "https://api.hardcover.app/v1/graphql"
WANT, READ = 1, 3

QUERY = """query ($status: Int!, $limit: Int!) {
  me {
    user_books(where: {status_id: {_eq: $status}}, order_by: {date_added: desc}, limit: $limit) {
      book { id title contributions(limit: 1) { author { name } } }
    }
  }
}"""


def _token(raw: str) -> str:
    raw = (raw or "").strip()
    return raw[7:].strip() if raw.lower().startswith("bearer ") else raw


def _list(token: str, status: int, limit: int, session=None) -> list:
    http = session or requests
    try:
        r = http.post(URL, json={"query": QUERY, "variables": {"status": status, "limit": limit}},
                      headers={"Authorization": f"Bearer {_token(token)}", "Content-Type": "application/json"}, timeout=45)
    except requests.RequestException as e:
        raise SourceError(f"Couldn't reach Hardcover: {e}")
    if r.status_code in (401, 403):
        raise SourceError("Hardcover refused the token. Make a new one in Hardcover's Settings, API.")
    if r.status_code == 429:
        raise SourceError("Hardcover is rate limiting. It'll be tried again next sync.")
    if not r.ok:
        raise SourceError(f"Hardcover error {r.status_code}")
    body = r.json()
    if body.get("errors"):
        msg = body["errors"][0].get("message", "unknown error")
        if "jwt" in msg.lower() or "auth" in msg.lower():
            raise SourceError("Hardcover refused the token. Make a new one in Hardcover's Settings, API.")
        raise SourceError(f"Hardcover error: {msg}")
    me = (body.get("data") or {}).get("me") or []
    rows = me[0].get("user_books", []) if me else []
    books = []
    for row in rows:
        b = row.get("book") or {}
        if not b.get("id") or not b.get("title"):
            continue
        contribs = b.get("contributions") or []
        author = ((contribs[0] or {}).get("author") or {}).get("name", "") if contribs else ""
        books.append({"sg_id": f"hc:{b['id']}", "title": b["title"], "author": author, "isbn": None,
                      "exact": [f"hc:{b['id']}"]})
    return books


def read_shelves(cfg, reader: dict, session=None) -> tuple:
    token = reader.get("hc_token", "")
    if not _token(token):
        raise SourceError("No Hardcover API token")
    to_read = _list(token, WANT, 1000, session)
    read = _list(token, READ, 20 * cfg.read_pages, session) if cfg.unmonitor_read else []
    return to_read, read
