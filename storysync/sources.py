"""Where a reader's shelves come from. StorySync reads StoryGraph."""

from . import storygraph


def read_shelves(cfg, reader: dict) -> tuple:
    return storygraph.read_shelves(cfg, reader)


def missing(reader: dict) -> list:
    """What this reader still needs, in plain words."""
    if not storygraph.username(reader.get("sg_username", "")):
        return ["StoryGraph profile link"]
    if bool(reader.get("sg_email")) != bool(reader.get("sg_password")):
        return ["StoryGraph " + ("password" if reader.get("sg_email") else "email")]
    return []
