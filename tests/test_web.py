import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from storysync import web
from storysync.config import Config


def make(tmp_path, readers=None, **kw):
    cfg = Config(data_dir=tmp_path, chaptarr_url="http://chaptarr:8789", chaptarr_api_key="k",
                 readers=readers if readers is not None else [], **kw)
    data = {"books": {}, "last_run": None}
    settings, saved, runs = {}, [], []
    app = web.App(cfg, data, settings, lambda: saved.append(1), lambda: runs.append(1), lambda: False,
                  lambda: "14:00", lambda url, key: None)
    return app, cfg, data, settings, runs


def form(**kw):
    return {k: [v] if isinstance(v, str) else v for k, v in kw.items()}


def test_setup_asks_for_a_reader_first(tmp_path):
    app, *_ = make(tmp_path)
    page = app.render()
    assert "Finish setting up" in page and "Add at least one reader" in page


def test_adding_the_first_reader_starts_a_sync(tmp_path):
    app, cfg, _, settings, runs = make(tmp_path)
    msg, ok = app.save_reader(form(name="Jeff", sg_username="https://app.thestorygraph.com/profile/jeff",
                                   sg_email="j@example.com", sg_password="secret"))
    assert ok and "first sync" in msg and runs
    assert cfg.readers[0]["sg_username"] == "jeff"           # pasted profile address works
    assert settings["readers"][0]["sg_password"] == "secret"


def test_passwords_are_never_shown_back(tmp_path):
    app, *_ = make(tmp_path, readers=[{"id": "a", "name": "Jeff", "sg_username": "jeff", "sg_email": "j@x", "sg_password": "hunter22"}])
    page = app.render()
    assert "hunter22" not in page and 'value="k"' not in page
    assert "Saved. Leave blank to keep it." in page


def test_editing_a_reader_keeps_the_password_when_left_blank(tmp_path):
    app, cfg, *_ = make(tmp_path, readers=[{"id": "a", "name": "Jeff", "sg_username": "jeff", "sg_email": "j@x", "sg_password": "pw"}])
    app.save_reader(form(name="Jeff P", sg_username="jeff", sg_email="j@x", sg_password=""), "a")
    assert cfg.readers[0]["name"] == "Jeff P" and cfg.readers[0]["sg_password"] == "pw"


def test_second_reader_and_remove(tmp_path):
    app, cfg, *_ = make(tmp_path, readers=[{"id": "a", "name": "Jeff", "sg_username": "jeff", "sg_email": "j@x", "sg_password": "pw"}])
    app.save_reader(form(name="Janelle", sg_username="janelle", sg_email="n@x", sg_password="pw2"))
    assert [r["name"] for r in cfg.readers] == ["Jeff", "Janelle"]
    app.remove_reader(cfg.readers[0]["id"])
    assert [r["name"] for r in cfg.readers] == ["Janelle"]


def test_settings_checkboxes(tmp_path):
    app, cfg, *_ = make(tmp_path)
    assert app.update_settings({})[1] is False
    msg, ok = app.update_settings(form(media=["ebook"], search="1"))
    assert ok and cfg.media_types == ["ebook"] and cfg.search_on_monitor and not cfg.unmonitor_read


def test_chaptarr_settings_validate(tmp_path):
    app, cfg, *_ = make(tmp_path)
    assert app.update_chaptarr(form(chaptarr_url="chaptarr:8789", sync_minutes="360"))[1] is False
    assert app.update_chaptarr(form(chaptarr_url="http://x:8789", sync_minutes="5"))[1] is False
    msg, ok = app.update_chaptarr(form(chaptarr_url="http://10.0.0.5:8789/", sync_minutes="120", chaptarr_api_key=""))
    assert ok and cfg.chaptarr_url == "http://10.0.0.5:8789" and cfg.chaptarr_api_key == "k" and cfg.sync_minutes == 120


@pytest.fixture
def server(tmp_path, monkeypatch):
    app, *_ = make(tmp_path)
    captured = {}
    monkeypatch.setattr(web, "ThreadingHTTPServer",
                        lambda addr, h: captured.setdefault("s", ThreadingHTTPServer(("127.0.0.1", 0), h)))
    threading.Thread(target=web.serve, args=(app, 0), daemon=True).start()
    while "s" not in captured:
        pass
    yield f"http://127.0.0.1:{captured['s'].server_port}", app
    captured["s"].shutdown()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def call(url, data=None, cookie=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None)
    if cookie:
        req.add_header("Cookie", cookie)
    opener = urllib.request.build_opener(NoRedirect)
    try:
        r = opener.open(req)
        return r.status, r.read().decode(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), e.headers


def test_page_needs_a_password_and_a_sign_in(server):
    base, app = server
    status, body, _ = call(base + "/")
    assert "Create a password" in body
    assert "match" in call(base + "/setup", {"password": "longpass1", "confirm": "different1"})[1]
    status, _, headers = call(base + "/setup", {"password": "longpass1", "confirm": "longpass1"})
    assert status == 303 and "storysync_session=" in headers["Set-Cookie"]
    cookie = headers["Set-Cookie"].split(";")[0]
    assert "Finish setting up" in call(base + "/", cookie=cookie)[1]
    assert "Sign in" in call(base + "/")[1]                                    # no cookie, no settings
    assert call(base + "/login", {"password": "wrong"})[0] == 401
    status, _, headers = call(base + "/login", {"password": "longpass1"})
    assert status == 303 and "storysync_session=" in headers["Set-Cookie"]
    assert call(base + "/health")[1] == "ok"
    assert "admin_hash" in app.settings and "longpass1" not in str(app.settings)


def test_dry_run_can_be_turned_off_on_the_page(tmp_path):
    app, cfg, *_ = make(tmp_path, dry_run=True)
    assert "Dry run is on" in app.render() or "Finish setting up" in app.render()
    msg, ok = app.update_settings(form(media=["audiobook", "ebook"], search="1", unmonitor="1"))
    assert ok and cfg.dry_run is False and "real changes" in msg
    app.update_settings(form(media=["audiobook"], dry_run="1"))
    assert cfg.dry_run is True


def test_goodreads_and_hardcover_readers(tmp_path):
    app, cfg, _, settings, _ = make(tmp_path)
    msg, ok = app.save_reader(form(name="Janelle", service="goodreads", gr_profile="not a link"))
    assert not ok and "Goodreads profile" in msg
    assert app.save_reader(form(name="Janelle", service="goodreads", gr_profile="https://www.goodreads.com/user/show/123-j"))[1]
    assert not app.save_reader(form(name="Kid", service="hardcover", hc_token=""))[1]
    assert app.save_reader(form(name="Kid", service="hardcover", hc_token="Bearer secret-token"))[1]
    page = app.render()
    assert "secret-token" not in page and "Goodreads · profile 123" in page and "Hardcover · API token" in page
    kid = next(r for r in cfg.readers if r["name"] == "Kid")
    app.save_reader(form(name="Kid B", service="hardcover", hc_token=""), kid["id"])
    assert kid["hc_token"] == "Bearer secret-token" and kid["name"] == "Kid B"


def test_storygraph_reader_with_just_a_profile_link(tmp_path):
    app, cfg, *_ = make(tmp_path)
    msg, ok = app.save_reader(form(name="Jeff", service="storygraph", sg_username="https://app.thestorygraph.com/profile/jeff"))
    assert ok and cfg.readers[0]["sg_username"] == "jeff" and not cfg.problems()
    assert not app.save_reader(form(name="X", service="storygraph", sg_username="x", sg_email="x@y.z"))[1]   # email without password
