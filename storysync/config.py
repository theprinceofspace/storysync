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
    chaptarr_url: str = "http://host.docker.internal:8789"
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

    @property
    def state_file(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def session_file(self) -> Path:
        return self.data_dir / "storygraph-session.json"

    def problems(self) -> list:
        """Settings that are missing or wrong, in plain words."""
        out = []
        for name, value in (("SG_EMAIL", self.sg_email), ("SG_PASSWORD", self.sg_password),
                            ("SG_USERNAME", self.sg_username), ("CHAPTARR_API_KEY", self.chaptarr_api_key)):
            if not value:
                out.append(f"{name} is not set")
        bad = [m for m in self.media_types if m not in ("audiobook", "ebook")]
        if bad or not self.media_types:
            out.append("MEDIA_TYPES must be audiobook, ebook, or both")
        return out


def load() -> Config:
    return Config(
        sg_email=os.environ.get("SG_EMAIL", ""),
        sg_password=os.environ.get("SG_PASSWORD", ""),
        sg_username=os.environ.get("SG_USERNAME", "").strip().strip("/"),
        chaptarr_url=os.environ.get("CHAPTARR_URL", os.environ.get("CHAPTARR_HOST", "http://host.docker.internal:8789")).rstrip("/"),
        chaptarr_api_key=os.environ.get("CHAPTARR_API_KEY", os.environ.get("CHAPTARR_APIKEY", "")),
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
