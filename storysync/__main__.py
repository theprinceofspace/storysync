"""Run StorySync: the web page, plus a sync on start and then on a schedule."""

import logging
import threading
from datetime import datetime, timedelta

from . import VERSION, config, state as st, web
from .chaptarr import Chaptarr
from .sync import Sync

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
for noisy in ("urllib3", "requests"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger("storysync")


def main():
    cfg = config.load()
    log.info(f"StorySync {VERSION} starting")
    data = st.load(cfg.state_file)
    settings = st.load_settings(cfg.settings_file)
    if data.get("settings") and not settings:          # carry over checkboxes saved by 1.0 previews
        settings.update(data.pop("settings"))
    web.apply_settings(cfg, settings)

    lock, wake = threading.Lock(), threading.Event()
    next_at = {"time": None}

    def save_settings():
        st.save(cfg.settings_file, settings, private=True)

    app = web.App(cfg, data, settings, save_settings, wake.set, lock.locked,
                  lambda: next_at["time"].strftime("%H:%M") if next_at["time"] else None,
                  lambda url, key: Chaptarr(url, key))
    threading.Thread(target=web.serve, args=(app, cfg.port), daemon=True).start()
    if cfg.dry_run:
        log.info("DRY RUN is on: StorySync will only log what it would change.")

    while True:
        problems = cfg.problems()
        if problems:
            log.info("Waiting for setup on the web page: " + "; ".join(problems))
            next_at["time"] = None
            wake.wait()
            wake.clear()
            continue
        with lock:
            client = Chaptarr(cfg.chaptarr_url, cfg.chaptarr_api_key, cfg.dry_run)
            Sync(cfg, client, data).run()
            st.save(cfg.state_file, data)
        next_at["time"] = datetime.now() + timedelta(minutes=cfg.sync_minutes)
        log.info(f"Next sync in {cfg.sync_minutes // 60}h {cfg.sync_minutes % 60}m")
        if wake.wait(timeout=cfg.sync_minutes * 60):
            log.info("Sync started from the web page")
        wake.clear()


if __name__ == "__main__":
    main()
