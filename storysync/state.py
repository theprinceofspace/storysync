"""What StorySync remembers between runs, kept in one small JSON file."""

import json
import logging
import os
from datetime import datetime, timezone

log = logging.getLogger(__name__)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hours_since(stamp: str) -> float:
    if not stamp:
        return 1e9
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).total_seconds() / 3600
    except ValueError:
        return 1e9


def load(path) -> dict:
    try:
        data = json.loads(path.read_text())
        if isinstance(data, dict) and isinstance(data.get("books"), dict):
            data.setdefault("last_run", None)
            data.setdefault("settings", {})
            return data
    except FileNotFoundError:
        pass
    except Exception as e:
        log.warning(f"Couldn't read {path} ({e}); starting fresh.")
    return {"books": {}, "last_run": None, "settings": {}}


def save(path, data: dict, private: bool = False):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    if private:
        os.chmod(tmp, 0o600)   # holds passwords: readable only by its owner
    os.replace(tmp, path)   # never leaves a half-written file


def load_settings(path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        log.warning(f"Couldn't read {path} ({e}); using defaults.")
        return {}
