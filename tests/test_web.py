from storysync.config import Config
from storysync.web import App, apply_settings


def make():
    cfg = Config()
    data = {"books": {}, "last_run": None, "settings": {}}
    saved = []
    app = App(cfg, data, lambda: saved.append(1), lambda: None, lambda: False, lambda: "14:00")
    return app, cfg, data, saved


def test_page_renders_before_first_sync():
    app, *_ = make()
    page = app.render()
    assert "Not run yet" in page and 'value="audiobook" checked' in page


def test_settings_checkboxes_save_and_apply():
    app, cfg, data, saved = make()
    msg = app.update_settings({"media": ["ebook"], "search": ["1"]})
    assert msg.startswith("Saved") and saved
    assert cfg.media_types == ["ebook"] and cfg.search_on_monitor and not cfg.unmonitor_read
    assert data["settings"]["media_types"] == ["ebook"]


def test_at_least_one_format_required():
    app, cfg, *_ = make()
    assert "at least one" in app.update_settings({})
    assert cfg.media_types == ["audiobook", "ebook"]


def test_saved_settings_override_env():
    cfg = Config()
    apply_settings(cfg, {"media_types": ["audiobook"], "unmonitor_read": False})
    assert cfg.media_types == ["audiobook"] and cfg.unmonitor_read is False


def test_last_run_lists_unmatched_books():
    app, cfg, data, _ = make()
    data["last_run"] = {"finished": "2026-12-29T15:00:00+00:00", "ok": True, "error": None, "added": ["Circe (audiobook)"],
                        "monitored": [], "unmonitored": [], "unmatched": [{"title": "Zine", "author": "Nobody"}], "errors": []}
    page = app.render()
    assert "Circe (audiobook)" in page and "Zine by Nobody" in page and "Couldn't match" in page
