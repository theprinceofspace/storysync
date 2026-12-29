"""Settings, read from environment variables (usually set in .env)."""

import os
from dataclasses import dataclass, field
from pathlib import Path


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _list(name: str, default: str) -> list:
    return [p.strip().lower() for p in os.environ.get(name, default).split(",") if p.strip()]


@dataclass
class Config:
    sg_email: str = ""
    sg_password: str = ""
    sg_username: str = ""
    chaptarr_url: str = ""
    chaptarr_api_key: str = ""
    media_types: list = field(default_factory=lambda: ["audiobook", "ebook"])
    search_on_monitor: bool = True
    unmonitor_read: bool = True
    read_pages: int = 1
    sync_minutes: int = 360
    retry_unmatched_hours: int = 24
    dry_run: bool = False
    data_dir: Path = Path("/data")
    port: int = 8790
    audiobook_root_folder: str = ""
    ebook_root_folder: str = ""
    readers: list = field(default_factory=list)   # [{"id", "name", "sg_email", "sg_password", "sg_username"}]

    @property
    def state_file(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def settings_file(self) -> Path:
        return self.data_dir / "settings.json"

    def session_file(self, reader: dict) -> Path:
        return self.data_dir / "sessions" / f"{reader['id']}.json"

    def problems(self) -> list:
        """Settings that are missing or wrong, in plain words."""
        out = []
        if not self.readers:
            out.append("Add at least one StoryGraph reader")
        for r in self.readers:
            missing = [label for key, label in (("sg_email", "email"), ("sg_password", "password"), ("sg_username", "username"))
                       if not r.get(key)]
            if missing:
                out.append(f"{r.get('name') or 'A reader'} is missing their StoryGraph {', '.join(missing)}")
        for label, value in (("Chaptarr address", self.chaptarr_url), ("Chaptarr API key", self.chaptarr_api_key)):
            if not value:
                out.append(f"{label} is missing")
        bad = [m for m in self.media_types if m not in ("audiobook", "ebook")]
        if bad or not self.media_types:
            out.append("Pick audiobooks, ebooks, or both")
        return out


def env_reader(cfg) -> list:
    """A reader set up in .env, if there is one."""
    if cfg.sg_email or cfg.sg_username:
        return [{"id": "env", "name": cfg.sg_username or "Reader", "sg_email": cfg.sg_email,
                 "sg_password": cfg.sg_password, "sg_username": cfg.sg_username}]
    return []


def load() -> Config:
    cfg = _from_env()
    cfg.readers = env_reader(cfg)
    return cfg


def _from_env() -> Config:
    return Config(
        sg_email=os.environ.get("SG_EMAIL", ""),
        sg_password=os.environ.get("SG_PASSWORD", ""),
        sg_username=os.environ.get("SG_USERNAME", "").strip().strip("/"),
        chaptarr_url=(os.environ.get("CHAPTARR_URL") or os.environ.get("CHAPTARR_HOST") or "").rstrip("/"),
        chaptarr_api_key=os.environ.get("CHAPTARR_API_KEY") or os.environ.get("CHAPTARR_APIKEY") or "",
        media_types=_list("MEDIA_TYPES", "audiobook,ebook"),
        search_on_monitor=_bool("SEARCH_ON_MONITOR", True),
        unmonitor_read=_bool("UNMONITOR_READ", True),
        read_pages=max(1, int(os.environ.get("READ_PAGES", "1"))),
        sync_minutes=max(30, int(os.environ.get("SYNC_MINUTES", "360"))),
        retry_unmatched_hours=max(1, int(os.environ.get("RETRY_UNMATCHED_HOURS", "24"))),
        dry_run=_bool("DRY_RUN", False),
        data_dir=Path(os.environ.get("DATA_DIR", "/data")),
        port=int(os.environ.get("PORT", "8790")),
        audiobook_root_folder=os.environ.get("AUDIOBOOK_ROOT_FOLDER", "").strip(),
        ebook_root_folder=os.environ.get("EBOOK_ROOT_FOLDER", "").strip(),
    )
