"""Decide whether a Chaptarr search result is the same book as a StoryGraph book.

Titles rarely match exactly between StoryGraph and Chaptarr: subtitles, series names in
brackets, "The", punctuation and accents all differ. So both sides are normalized first,
and a result must match on title *and* author.
"""

import re
import unicodedata
from difflib import SequenceMatcher

TITLE_THRESHOLD = 0.88

_ARTICLES = re.compile(r"^(the|a|an)\s+")
_BRACKETS = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_NON_WORD = re.compile(r"[^a-z0-9]+")


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def normalize(text: str) -> str:
    text = _ascii(text).replace("&", " and ")
    text = _BRACKETS.sub(" ", text)
    text = _NON_WORD.sub(" ", text).strip()
    return _ARTICLES.sub("", text).strip()


def main_title(text: str) -> str:
    """The title without its subtitle: 'Dune: Deluxe Edition' -> 'Dune'."""
    raw = _BRACKETS.sub(" ", text or "")
    for sep in (":", " - ", " – ", " — "):
        if sep in raw:
            raw = raw.split(sep, 1)[0]
    return normalize(raw)


def title_score(a: str, b: str) -> float:
    pairs = [(normalize(a), normalize(b)), (main_title(a), main_title(b)),
             (normalize(a), main_title(b)), (main_title(a), normalize(b))]
    best = 0.0
    for x, y in pairs:
        if x and y:
            best = max(best, 1.0 if x == y else SequenceMatcher(None, x, y).ratio())
    return best


def _name_parts(name: str) -> list:
    return [p for p in normalize(name).split() if len(p) > 1]


def authors_match(sg_author: str, result_author: str) -> bool:
    """Same author if the last names agree (allows initials, middle names, 'Jr.')."""
    if not sg_author or not result_author:
        return False
    a, b = _name_parts(sg_author), _name_parts(result_author)
    if not a or not b:
        return False
    suffixes = {"jr", "sr", "ii", "iii", "iv"}
    a = [p for p in a if p not in suffixes] or a
    b = [p for p in b if p not in suffixes] or b
    return a[-1] == b[-1] or SequenceMatcher(None, " ".join(a), " ".join(b)).ratio() >= 0.9


def best_match(book: dict, results: list):
    """Pick the result that is this book, or None if none is a confident match.
    Prefers results that are already in the Chaptarr library."""
    scored = []
    for r in results:
        author = (r.get("author") or {}).get("authorName") or r.get("authorTitle") or ""
        if not authors_match(book.get("author", ""), author):
            continue
        score = title_score(book.get("title", ""), r.get("title", ""))
        if score >= TITLE_THRESHOLD:
            in_library = bool(r.get("localAudiobookBooks") or r.get("localEbookBooks"))
            scored.append((score, in_library, r))
    if not scored:
        return None
    scored.sort(key=lambda s: (round(s[0], 2), s[1]), reverse=True)
    return scored[0][2]
