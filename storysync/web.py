"""StorySync's web page: setup, sign-in, the last sync, readers, and settings."""

import html
import json
import logging
import secrets
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from . import VERSION, auth, sources
from .goodreads import user_id as goodreads_id

log = logging.getLogger(__name__)
COOKIE = "storysync_session"

STYLE = """:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#12131a;color:#e6e6ee}
main{max-width:760px;margin:0 auto;padding:28px 18px 60px}main.narrow{max-width:420px;padding-top:12vh}
h1{font-size:22px;margin:0}h2{font-size:15px;margin:0 0 10px;color:#fff}
.sub{color:#8a8aa0;font-size:13px;margin:2px 0 22px}
.card{background:#1b1c26;border:1px solid #2a2b38;border-radius:12px;padding:16px 18px;margin-bottom:14px}
.card.attn{border-color:#7c6ef7}
.row{display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap}
.pill{font-size:12px;font-weight:600;padding:3px 10px;border-radius:99px}
.ok{background:#16301f;color:#5fd38a}.bad{background:#3a1a1e;color:#f0868f}.run{background:#2a2550;color:#b3a8ff}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:12px}
.stat{background:#14151d;border-radius:8px;padding:10px;text-align:center}.stat b{display:block;font-size:20px}
.stat span{font-size:11px;color:#8a8aa0;text-transform:uppercase;letter-spacing:.05em}
ul{margin:6px 0 0;padding-left:18px}li{margin:2px 0}.muted{color:#8a8aa0;font-size:13px}
label.check{display:flex;gap:10px;align-items:flex-start;margin:8px 0;cursor:pointer}
input[type=checkbox]{width:18px;height:18px;margin-top:2px;accent-color:#7c6ef7}
label.field{display:block;margin:10px 0}label.field span{display:block;font-size:13px;color:#b8b8c8;margin-bottom:4px}
select,input[type=text],input[type=email],input[type=password],input[type=url],input[type=number]{width:100%;background:#12131a;border:1px solid #33344a;
border-radius:8px;color:#e6e6ee;padding:9px 11px;font-size:14px}input:focus{outline:none;border-color:#7c6ef7}
small{display:block;color:#8a8aa0;font-size:12px;margin-top:3px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:0 12px}
button{background:#7c6ef7;color:#fff;border:0;border-radius:8px;padding:9px 16px;font-size:14px;font-weight:600;cursor:pointer}
button.ghost{background:#262736;color:#d6d6e4}button.danger{background:none;color:#f0868f;padding:9px 4px}button:disabled{opacity:.5;cursor:default}
.err{color:#f0868f;font-size:13px;margin-top:8px}.good{color:#5fd38a;font-size:13px;margin-top:8px}
hr{border:0;border-top:1px solid #2a2b38;margin:14px 0}
details.reader{border-top:1px solid #2a2b38;padding:10px 0}details.reader:first-of-type{border-top:0}
details.reader summary{cursor:pointer;list-style:none;display:flex;justify-content:space-between;align-items:center;gap:10px}
details.reader summary::-webkit-details-marker{display:none}
details.add summary{cursor:pointer;color:#b3a8ff;font-weight:600;list-style:none;margin-top:6px}
@media(max-width:560px){.stats{grid-template-columns:repeat(2,1fr)}.grid2{grid-template-columns:1fr}}"""


SCRIPT = """<script>
function pickService(sel){var f=sel.closest('form');f.querySelectorAll('.svc').forEach(function(d){
d.style.display=d.dataset.svc===sel.value?'':'none'});}
</script>"""


def page(body: str, narrow=False) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>StorySync</title><style>{STYLE}</style></head>'
            f'<body><main class="{"narrow" if narrow else ""}">{body}</main>{SCRIPT}</body></html>')


def esc(v) -> str:
    return html.escape(str(v if v is not None else ""))


def _item(i) -> str:
    if isinstance(i, str):
        return i
    text = i["title"] + (" by " + i["author"] if i.get("author") else "")
    return text + (f" (on {', '.join(i['who'])}'s list)" if i.get("who") else "")


def _list(title, items, note=""):
    if not items:
        return ""
    rows = "".join(f"<li>{esc(_item(i))}</li>" for i in items[:100])
    return f'<div class="card"><h2>{esc(title)}</h2>{note}<ul>{rows}</ul></div>'


def apply_settings(cfg, settings: dict):
    """Values saved on the page take priority over .env."""
    if settings.get("media_types"):
        cfg.media_types = [m for m in settings["media_types"] if m in ("audiobook", "ebook")] or cfg.media_types
    for key in ("search_on_monitor", "unmonitor_read", "dry_run"):
        if key in settings:
            setattr(cfg, key, bool(settings[key]))
    if settings.get("chaptarr_url"):
        cfg.chaptarr_url = str(settings["chaptarr_url"]).rstrip("/")
    if settings.get("chaptarr_api_key"):
        cfg.chaptarr_api_key = settings["chaptarr_api_key"]
    if settings.get("sync_minutes"):
        cfg.sync_minutes = max(30, int(settings["sync_minutes"]))
    if "readers" in settings:
        cfg.readers = settings["readers"]


class App:
    """Shared between the web page and the sync loop."""

    def __init__(self, cfg, data, settings, save_settings, run_now, is_running, next_run, make_client):
        self.cfg, self.data, self.settings = cfg, data, settings
        self.save_settings = save_settings
        self.run_now, self.is_running, self.next_run = run_now, is_running, next_run
        self.make_client = make_client

    # ---------------------------------------------------------------- pages
    def setup_page(self, error=""):
        return page(f"""<h1>StorySync</h1><div class="sub">Welcome. First, protect this page.</div>
<form class="card" method="post" action="/setup"><h2>Create a password</h2>
<div class="muted">This page will hold your StoryGraph and Chaptarr sign-in details, so it needs its own password.</div>
<label class="field"><span>Password</span><input type="password" name="password" minlength="8" required autofocus>
<small>At least 8 characters.</small></label>
<label class="field"><span>Password again</span><input type="password" name="confirm" minlength="8" required></label>
{f'<div class="err">{esc(error)}</div>' if error else ''}
<button style="width:100%;margin-top:6px">Continue</button></form>""", narrow=True)

    def login_page(self, error=""):
        return page(f"""<h1>StorySync</h1><div class="sub">StoryGraph → Chaptarr</div>
<form class="card" method="post" action="/login"><h2>Sign in</h2>
<label class="field"><span>Password</span><input type="password" name="password" required autofocus></label>
{f'<div class="err">{esc(error)}</div>' if error else ''}
<button style="width:100%;margin-top:6px">Sign in</button></form>""", narrow=True)

    def header(self):
        return (f'<div class="row"><div><h1>StorySync</h1><div class="sub">StoryGraph → Chaptarr · v{VERSION}</div></div>'
                f'<form method="post" action="/logout"><button class="ghost">Sign out</button></form></div>')

    def render(self, msg="", ok=True, section=""):
        note = lambda s: (f'<div class="{"good" if ok else "err"}">{esc(msg)}</div>' if msg and section == s else "")
        problems = self.cfg.problems()
        if problems:
            intro = ('<div class="card attn"><h2>Finish setting up</h2><div class="muted">Add a reader and your '
                     'Chaptarr connection below. The first sync starts as soon as everything is in place.</div><ul>'
                     + "".join(f"<li>{esc(p)}</li>" for p in problems) + "</ul></div>")
            return page(self.header() + intro + self.readers_card(note("readers"), attn=True)
                        + self.chaptarr_card(note("chaptarr"), attn=True) + self.settings_card(note("settings")))
        return page(self.header() + self.status_html() + self.settings_card(note("settings"))
                    + self.readers_card(note("readers")) + self.chaptarr_card(note("chaptarr")))

    def status_html(self):
        lr = self.data.get("last_run") or {}
        running = self.is_running()
        if running:
            pill = '<span class="pill run">Syncing now…</span>'
        elif not lr:
            pill = '<span class="pill run">Not run yet</span>'
        else:
            pill = '<span class="pill ok">OK</span>' if lr.get("ok") else '<span class="pill bad">Stopped</span>'
        last = f"Finished {lr['finished'].replace('T', ' ')[:16]} UTC" if lr.get("finished") else "Waiting for the first sync."
        if lr.get("dry_run"):
            last += " · dry run, nothing was changed"
        nxt = self.next_run()
        would = "Would be " if lr.get("dry_run") else ""
        lists = (_list(f"{would}{'added' if would else 'Added'} to Chaptarr", lr.get("added"))
                 + _list(f"{would}{'monitored' if would else 'Monitored'}", lr.get("monitored"))
                 + _list(f"{would}{'unmonitored' if would else 'Unmonitored'} (read)", lr.get("unmonitored"))
                 + _list("Couldn't match", lr.get("unmatched"),
                         '<div class="muted">These To Read books weren\'t found in Chaptarr\'s book search. StorySync tries them again '
                         f'every {self.cfg.retry_unmatched_hours} hours. You can also add them in Chaptarr by hand.</div>')
                 + _list("Problems", lr.get("errors")))
        error = f'<div class="err">{esc(lr["error"])}</div>' if lr.get("error") else ""
        if self.cfg.dry_run:
            error += '<div class="muted" style="margin-top:6px">Dry run is on. Turn it off under What to sync when the matches look right.</div>'
        n = lambda k: len(lr.get(k) or [])
        return f"""<div class="card"><div class="row"><h2 style="margin:0">Last sync</h2>{pill}</div>
<div class="muted" style="margin-top:4px">{esc(last)}</div>{error}
<div class="stats"><div class="stat"><b>{n('added')}</b><span>Added</span></div><div class="stat"><b>{n('monitored')}</b><span>Monitored</span></div>
<div class="stat"><b>{n('unmonitored')}</b><span>Unmonitored</span></div><div class="stat"><b>{n('unmatched')}</b><span>Unmatched</span></div></div>
<form method="post" action="/run" style="margin-top:14px" class="row"><span class="muted">{esc(f"Next sync about {nxt}" if nxt and not running else "")}</span>
<button {"disabled" if running else ""}>{"Syncing…" if running else "Run now"}</button></form></div>{lists}"""

    def settings_card(self, note=""):
        c = self.cfg
        ck = lambda on: "checked" if on else ""
        return f"""<div class="card"><h2>What to sync</h2><form method="post" action="/settings">
<div class="muted">Add these formats to Chaptarr for books on a To Read shelf:</div>
<label class="check"><input type="checkbox" name="media" value="audiobook" {ck("audiobook" in c.media_types)}> <span><b>Audiobooks</b></span></label>
<label class="check"><input type="checkbox" name="media" value="ebook" {ck("ebook" in c.media_types)}> <span><b>Ebooks</b></span></label>
<hr>
<label class="check"><input type="checkbox" name="search" value="1" {ck(c.search_on_monitor)}> <span><b>Search right away</b><br><span class="muted">When a book is added or monitored, Chaptarr starts looking for it immediately.</span></span></label>
<label class="check"><input type="checkbox" name="unmonitor" value="1" {ck(c.unmonitor_read)}> <span><b>Unmonitor books that have been read</b><br><span class="muted">Unless the book is still on another reader's To Read shelf.</span></span></label>
<hr>
<label class="check"><input type="checkbox" name="dry_run" value="1" {ck(c.dry_run)}> <span><b>Dry run</b><br><span class="muted">Show what StorySync would change without changing anything in Chaptarr. Handy for checking matches first.</span></span></label>
{note}<div class="row" style="margin-top:10px"><span></span><button class="ghost">Save</button></div>
</form></div>"""

    def _reader_fields(self, r=None):
        r = r or {}
        kind = sources.service(r) if r else "storygraph"
        opts = "".join(f'<option value="{k}" {"selected" if k == kind else ""}>{v}</option>' for k, v in sources.SERVICES.items())
        show = lambda k: "" if k == kind else ' style="display:none"'
        pw = r.get("sg_password")
        tok = r.get("hc_token")
        return f"""<div class="grid2">
<label class="field"><span>Name</span><input type="text" name="name" value="{esc(r.get('name'))}" placeholder="Who reads on this account" required></label>
<label class="field"><span>Service</span><select name="service" onchange="pickService(this)">{opts}</select></label></div>
<div class="svc" data-svc="storygraph"{show("storygraph")}>
<label class="field"><span>StoryGraph profile link</span><input type="text" name="sg_username" value="{esc(('https://app.thestorygraph.com/profile/' + r['sg_username']) if r.get('sg_username') else '')}"
 placeholder="https://app.thestorygraph.com/profile/yourname" autocapitalize="none">
<small>Open the StoryGraph profile and copy its address.</small></label>
<div class="grid2">
<label class="field"><span>StoryGraph email <span class="muted">(optional)</span></span><input type="email" name="sg_email" value="{esc(r.get('sg_email'))}" autocomplete="off"></label>
<label class="field"><span>StoryGraph password <span class="muted">(optional)</span></span><input type="password" name="sg_password" autocomplete="new-password" placeholder="{'••••••••' if pw else ''}">
<small>{'Saved. Leave blank to keep it.' if pw else ''}</small></label></div>
<small style="margin-top:-4px">Only needed if StoryGraph won't show the shelves without signing in. StorySync will tell you if so.</small></div>
<div class="svc" data-svc="goodreads"{show("goodreads")}>
<label class="field"><span>Goodreads profile link</span><input type="text" name="gr_profile" value="{esc(r.get('gr_profile'))}" placeholder="https://www.goodreads.com/user/show/12345-name">
<small>Open the Goodreads profile and copy its address. No password needed, but the profile must be visible to Anyone (Goodreads: Account settings, Privacy).</small></label></div>
<div class="svc" data-svc="hardcover"{show("hardcover")}>
<label class="field"><span>Hardcover API token</span><input type="password" name="hc_token" autocomplete="off" placeholder="{'••••••••' if tok else ''}">
<small>{'Saved. Leave blank to keep it.' if tok else 'In Hardcover: Settings, API. Copy the token, with or without "Bearer".'}</small></label></div>"""

    def readers_card(self, note="", attn=False):
        rows = ""
        for r in self.cfg.readers:
            rid = esc(r["id"])
            kind = sources.service(r)
            who = {"storygraph": r.get("sg_username"), "goodreads": "profile " + goodreads_id(r.get("gr_profile", "")),
                   "hardcover": "API token"}.get(kind, "")
            rows += f"""<details class="reader"><summary><span><b>{esc(r.get('name'))}</b>
<span class="muted"> · {sources.SERVICES[kind]} · {esc(who)}</span></span><span class="muted">Edit</span></summary>
<form method="post" action="/readers/{rid}/save">{self._reader_fields(r)}
<div class="row"><button class="danger" formaction="/readers/{rid}/remove"
 onclick="return confirm('Remove this reader? Their books stay in Chaptarr.')">Remove reader</button>
<button class="ghost">Save</button></div></form></details>"""
        empty = '<div class="muted">No readers yet. Add the first one below.</div>' if not rows else ""
        return f"""<div class="card{' attn' if attn else ''}"><h2>Readers</h2>
<div class="muted" style="margin-bottom:6px">Each reader is a StoryGraph, Goodreads or Hardcover account. Everyone's To Read books get added.</div>
{empty}{rows}{note}
<details class="add" {'open' if not rows else ''}><summary>+ Add a reader</summary>
<form method="post" action="/readers/add">{self._reader_fields()}
<div class="row"><span class="muted">Sign-in details stay on this server.</span><button>Add reader</button></div></form></details></div>"""

    def chaptarr_card(self, note="", attn=False):
        c = self.cfg
        return f"""<form class="card{' attn' if attn else ''}" method="post" action="/chaptarr"><h2>Chaptarr</h2>
<div class="grid2">
<label class="field"><span>Address</span><input type="url" name="chaptarr_url" value="{esc(c.chaptarr_url)}" placeholder="http://192.168.1.20:8789"></label>
<label class="field"><span>API key</span><input type="password" name="chaptarr_api_key" placeholder="{'••••••••' if c.chaptarr_api_key else ''}" autocomplete="off">
<small>{'Saved. Leave blank to keep it.' if c.chaptarr_api_key else 'In Chaptarr: Settings, General, API Key.'}</small></label></div>
<label class="field" style="max-width:220px"><span>Sync every (minutes)</span><input type="number" name="sync_minutes" min="30" value="{esc(c.sync_minutes)}">
<small>360 is every 6 hours.</small></label>
{note}<div class="row" style="margin-top:10px"><button class="ghost" formaction="/test-chaptarr">Test connection</button><button>Save</button></div></form>"""

    # ---------------------------------------------------------------- actions
    def _saved(self, became_ready: bool) -> str:
        if self.cfg.problems():
            return "Saved. A few details are still missing."
        if became_ready or not self.data.get("last_run"):
            self.run_now()
            return "Saved. The first sync is starting."
        return "Saved. Used from the next sync."

    def _readers(self) -> list:
        if "readers" not in self.settings:       # first edit: take over the reader from .env
            self.settings["readers"] = [dict(r) for r in self.cfg.readers]
        return self.settings["readers"]

    def create_password(self, form) -> str:
        pw, again = form.get("password", [""])[0], form.get("confirm", [""])[0]
        if len(pw) < 8:
            return "Use at least 8 characters."
        if pw != again:
            return "The two passwords don't match."
        self.settings["admin_hash"] = auth.hash_password(pw)
        self.save_settings()
        return ""

    def update_settings(self, form: dict):
        media = [m for m in ("audiobook", "ebook") if m in form.get("media", [])]
        if not media:
            return "Pick at least one format.", False
        was_dry = self.cfg.dry_run
        self.settings.update(media_types=media, search_on_monitor="search" in form, unmonitor_read="unmonitor" in form,
                             dry_run="dry_run" in form)
        apply_settings(self.cfg, self.settings)
        self.save_settings()
        if was_dry and not self.cfg.dry_run:
            return "Saved. Dry run is off: the next sync makes real changes. Press Run now to start it.", True
        return "Saved. Used from the next sync.", True

    def save_reader(self, form: dict, reader_id: str = None):
        get = lambda k: form.get(k, [""])[0].strip()
        kind = get("service") or "storygraph"
        if kind not in sources.SERVICES:
            return "Pick a service.", False
        name = get("name")
        if not name:
            return "Fill in a name.", False
        readers = self._readers()
        reader = None
        if reader_id:
            reader = next((r for r in readers if r["id"] == reader_id), None)
            if not reader:
                return "That reader no longer exists.", False
        fields = {"name": name, "service": kind}
        if kind == "storygraph":
            from .storygraph import username as sg_name
            fields.update(sg_username=sg_name(get("sg_username")), sg_email=get("sg_email"))
            if not fields["sg_username"]:
                return "Paste the StoryGraph profile link.", False
            has_pw = bool(get("sg_password") or (reader and reader.get("sg_password")))
            if fields["sg_email"] and not has_pw:
                return "Add the StoryGraph password too, or leave the email blank.", False
            if has_pw and not fields["sg_email"]:
                return "Add the StoryGraph email too, or leave the password blank.", False
        elif kind == "goodreads":
            link = get("gr_profile")
            if not goodreads_id(link):
                return "That doesn't look like a Goodreads profile link. It should look like goodreads.com/user/show/12345-name", False
            fields["gr_profile"] = link
        elif kind == "hardcover":
            if not get("hc_token") and not (reader and reader.get("hc_token")):
                return "Fill in the Hardcover API token.", False
        was_ready = not self.cfg.problems()
        if reader is None:
            reader = {"id": secrets.token_hex(4)}
            readers.append(reader)
        if reader.get("sg_email") and reader.get("sg_email") != fields.get("sg_email"):
            self._forget_session(reader)          # different account: sign in fresh
        reader.update(fields)
        for secret in ("sg_password", "hc_token"):
            if get(secret):
                reader[secret] = get(secret)
                if secret == "sg_password":
                    self._forget_session(reader)
        apply_settings(self.cfg, self.settings)
        self.save_settings()
        return self._saved(not was_ready), True

    def remove_reader(self, reader_id: str):
        readers = self._readers()
        reader = next((r for r in readers if r["id"] == reader_id), None)
        if reader:
            readers.remove(reader)
            self._forget_session(reader)
            apply_settings(self.cfg, self.settings)
            self.save_settings()
        return "Reader removed.", True

    def _forget_session(self, reader):
        try:
            self.cfg.session_file(reader).unlink()
        except (FileNotFoundError, OSError):
            pass

    def update_chaptarr(self, form: dict):
        get = lambda k: form.get(k, [""])[0].strip()
        try:
            minutes = int(get("sync_minutes") or self.cfg.sync_minutes)
        except ValueError:
            return "Sync every must be a number of minutes.", False
        if minutes < 30:
            return "Sync at most every 30 minutes, to go easy on StoryGraph.", False
        url = get("chaptarr_url").rstrip("/")
        if url and not url.startswith(("http://", "https://")):
            return "The address should start with http:// or https://", False
        was_ready = not self.cfg.problems()
        self.settings["sync_minutes"] = minutes
        if url:
            self.settings["chaptarr_url"] = url
        if get("chaptarr_api_key"):
            self.settings["chaptarr_api_key"] = get("chaptarr_api_key")
        apply_settings(self.cfg, self.settings)
        self.save_settings()
        return self._saved(not was_ready), True

    def test_chaptarr(self, form: dict):
        url = form.get("chaptarr_url", [""])[0].strip().rstrip("/") or self.cfg.chaptarr_url
        key = form.get("chaptarr_api_key", [""])[0].strip() or self.cfg.chaptarr_api_key
        if not url or not key:
            return "Fill in the address and API key first.", False
        try:
            return f"Connected to Chaptarr {self.make_client(url, key).check()}. Remember to save.", True
        except Exception as e:
            return str(e), False


def serve(app: App, port: int):
    class Handler(BaseHTTPRequestHandler):
        def _token(self):
            jar = SimpleCookie(self.headers.get("Cookie", ""))
            return jar[COOKIE].value if COOKIE in jar else ""

        def _signed_in(self):
            return auth.valid_session(app.settings, self._token())

        def _send(self, body: str, status=200, ctype="text/html; charset=utf-8"):
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(data)

        def _redirect(self, to="/", cookie=None):
            self.send_response(303)
            self.send_header("Location", to)
            if cookie is not None:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()

        def _login_cookie(self):
            token = auth.new_session(app.settings)
            app.save_settings()
            return f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={auth.SESSION_DAYS * 86400}"

        def do_GET(self):
            if self.path.startswith("/health"):
                return self._send("ok", ctype="text/plain")
            if not app.settings.get("admin_hash"):
                return self._send(app.setup_page()) if self.path in ("/", "/setup") else self._redirect("/setup")
            if not self._signed_in():
                return self._send(app.login_page()) if self.path in ("/", "/login") else self._redirect("/login")
            if self.path.startswith("/api/status"):
                return self._send(json.dumps({"running": app.is_running(), "last_run": app.data.get("last_run")}),
                                  ctype="application/json")
            if self.path in ("/", "/index.html"):
                return self._send(app.render())
            self._redirect("/")

        def do_POST(self):
            length = min(int(self.headers.get("Content-Length") or 0), 20_000)
            form = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True)
            ip = self.client_address[0]
            if not app.settings.get("admin_hash"):
                if self.path != "/setup":
                    return self._redirect("/setup")
                error = app.create_password(form)
                return self._send(app.setup_page(error)) if error else self._redirect("/", self._login_cookie())
            if self.path == "/login":
                if auth.blocked(ip):
                    return self._send(app.login_page("Too many tries. Wait 15 minutes."), 429)
                if auth.check_password(form.get("password", [""])[0], app.settings["admin_hash"]):
                    return self._redirect("/", self._login_cookie())
                auth.failed(ip)
                return self._send(app.login_page("That password isn't right."), 401)
            if not self._signed_in():
                return self._redirect("/login")
            path = self.path
            if path == "/logout":
                auth.end_session(app.settings, self._token())
                app.save_settings()
                return self._redirect("/login", f"{COOKIE}=; Path=/; Max-Age=0")
            if path == "/run":
                if not app.cfg.problems():
                    app.run_now()
                return self._redirect("/")
            if path == "/settings":
                msg, ok = app.update_settings(form)
                return self._send(app.render(msg, ok, "settings"))
            if path == "/readers/add":
                msg, ok = app.save_reader(form)
                return self._send(app.render(msg, ok, "readers"))
            if path.startswith("/readers/") and path.endswith("/save"):
                msg, ok = app.save_reader(form, path.split("/")[2])
                return self._send(app.render(msg, ok, "readers"))
            if path.startswith("/readers/") and path.endswith("/remove"):
                msg, ok = app.remove_reader(path.split("/")[2])
                return self._send(app.render(msg, ok, "readers"))
            if path == "/chaptarr":
                msg, ok = app.update_chaptarr(form)
                return self._send(app.render(msg, ok, "chaptarr"))
            if path == "/test-chaptarr":
                msg, ok = app.test_chaptarr(form)
                return self._send(app.render(msg, ok, "chaptarr"))
            self._redirect("/")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    log.info(f"Web page on port {port}")
    server.serve_forever()
