"""Where a reader's shelves come from."""

from . import goodreads, hardcover, storygraph

SERVICES = {
    "storygraph": "StoryGraph",
    "goodreads": "Goodreads",
    "hardcover": "Hardcover",
}


def service(reader: dict) -> str:
    return reader.get("service") or "storygraph"


def read_shelves(cfg, reader: dict) -> tuple:
    kind = service(reader)
    if kind == "goodreads":
        return goodreads.read_shelves(cfg, reader)
    if kind == "hardcover":
        return hardcover.read_shelves(cfg, reader)
    return storygraph.read_shelves(cfg, reader)


def missing(reader: dict) -> list:
    """What this reader still needs, in plain words."""
    kind = service(reader)
    if kind == "goodreads":
        return [] if goodreads.user_id(reader.get("gr_profile", "")) else ["Goodreads profile link"]
    if kind == "hardcover":
        return [] if reader.get("hc_token") else ["Hardcover API token"]
    if not storygraph.username(reader.get("sg_username", "")):
        return ["StoryGraph profile link"]
    if bool(reader.get("sg_email")) != bool(reader.get("sg_password")):
        return ["StoryGraph " + ("password" if reader.get("sg_email") else "email")]
    return []
