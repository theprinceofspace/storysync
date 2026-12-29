"""Run StorySync: a sync on start, then on a schedule, with the status page alongside."""

import logging
import sys
import threading
import time
from datetime import datetime, timedelta

from . import VERSION, config, state as st, web
from .chaptarr import Chaptarr, ChaptarrError
from .sync import Sync

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
for noisy in ("urllib3", "requests"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger("storysync")


def main():
    cfg = config.load()
    log.info(f"StorySync {VERSION} starting")
    problems = cfg.problems()
    if problems:
        for p in problems:
            log.error(f"Setup problem: {p}")
        log.error("Fix these in your .env file and restart.")
        sys.exit(1)

    data = st.load(cfg.state_file)
    web.apply_settings(cfg, data.get("settings", {}))
    lock = threading.Lock()
    wake = threading.Event()
    next_at = {"time": None}

    def save():
        st.save(cfg.state_file, data)

    def is_running():
        return lock.locked()

    def next_run():
        t = next_at["time"]
        return t.strftime("%H:%M") if t else None

    app = web.App(cfg, data, save, wake.set, is_running, next_run)
    threading.Thread(target=web.serve, args=(app, cfg.port), daemon=True).start()

    client = Chaptarr(cfg.chaptarr_url, cfg.chaptarr_api_key, cfg.dry_run)
    try:
        log.info(f"Connected to Chaptarr {client.check()} at {cfg.chaptarr_url}")
    except ChaptarrError as e:
        log.error(f"Can't use Chaptarr yet: {e}. Will keep trying each sync.")
    if cfg.dry_run:
        log.info("DRY RUN is on: StorySync will only log what it would change.")

    while True:
        with lock:
            Sync(cfg, client, data).run()
            save()
        next_at["time"] = datetime.now() + timedelta(minutes=cfg.sync_minutes)
        log.info(f"Next sync in {cfg.sync_minutes // 60}h {cfg.sync_minutes % 60}m")
        wake.wait(timeout=cfg.sync_minutes * 60)
        if wake.is_set():
            log.info("Sync started from the status page")
        wake.clear()
        time.sleep(1)


if __name__ == "__main__":
    main()
