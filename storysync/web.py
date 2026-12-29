"""A small status page: what the last sync did, books it couldn't match, settings, and Run now."""

import html
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from . import VERSION

log = logging.getLogger(__name__)

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>StorySync</title>
<style>
:root{{color-scheme:dark}}*{{box-sizing:border-box}}
body{{margin:0;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#12131a;color:#e6e6ee}}
main{{max-width:760px;margin:0 auto;padding:28px 18px 60px}}
h1{{font-size:22px;margin:0}}h2{{font-size:15px;margin:0 0 10px;color:#fff}}
.sub{{color:#8a8aa0;font-size:13px;margin:2px 0 22px}}
.card{{background:#1b1c26;border:1px solid #2a2b38;border-radius:12px;padding:16px 18px;margin-bottom:14px}}
.row{{display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap}}
.pill{{font-size:12px;font-weight:600;padding:3px 10px;border-radius:99px}}
.ok{{background:#16301f;color:#5fd38a}}.bad{{background:#3a1a1e;color:#f0868f}}.run{{background:#2a2550;color:#b3a8ff}}
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:12px}}
.stat{{background:#14151d;border-radius:8px;padding:10px;text-align:center}}.stat b{{display:block;font-size:20px}}
.stat span{{font-size:11px;color:#8a8aa0;text-transform:uppercase;letter-spacing:.05em}}
ul{{margin:6px 0 0;padding-left:18px}}li{{margin:2px 0}}.muted{{color:#8a8aa0;font-size:13px}}
label.check{{display:flex;gap:10px;align-items:flex-start;margin:8px 0;cursor:pointer}}
input[type=checkbox]{{width:18px;height:18px;margin-top:2px;accent-color:#7c6ef7}}
button{{background:#7c6ef7;color:#fff;border:0;border-radius:8px;padding:9px 16px;font-size:14px;font-weight:600;cursor:pointer}}
button.ghost{{background:#262736;color:#d6d6e4}}
.err{{color:#f0868f;font-size:13px;margin-top:8px}}
@media(max-width:520px){{.stats{{grid-template-columns:repeat(2,1fr)}}}}
</style></head><body><main>
<h1>StorySync</h1><div class="sub">StoryGraph → Chaptarr · v{version}</div>
<div class="card"><div class="row"><h2 style="margin:0">Last sync</h2>{status_pill}</div>
<div class="muted" style="margin-top:4px">{last_line}</div>{error}
<div class="stats"><div class="stat"><b>{n_added}</b><span>Added</span></div><div class="stat"><b>{n_mon}</b><span>Monitored</span></div>
<div class="stat"><b>{n_unmon}</b><span>Unmonitored</span></div><div class="stat"><b>{n_unmatched}</b><span>Unmatched</span></div></div>
<form method="post" action="/run" style="margin-top:14px" class="row"><span class="muted">{next_line}</span>
<button {run_disabled}>{run_label}</button></form></div>
{lists}
<div class="card"><h2>Settings</h2>
<form method="post" action="/settings">
<div class="muted">Add these formats to Chaptarr for books on your To Read shelf:</div>
<label class="check"><input type="checkbox" name="media" value="audiobook" {ck_audio}> <span><b>Audiobooks</b></span></label>
<label class="check"><input type="checkbox" name="media" value="ebook" {ck_ebook}> <span><b>Ebooks</b></span></label>
<div style="border-top:1px solid #2a2b38;margin:12px 0"></div>
<label class="check"><input type="checkbox" name="search" value="1" {ck_search}> <span><b>Search right away</b><br><span class="muted">When a book is added or monitored, Chaptarr starts looking for it immediately.</span></span></label>
<label class="check"><input type="checkbox" name="unmonitor" value="1" {ck_unmon}> <span><b>Unmonitor books you've read</b><br><span class="muted">Books on your Read shelf stop being monitored in Chaptarr.</span></span></label>
<div class="row" style="margin-top:10px"><span class="muted">{saved}</span><button class="ghost">Save settings</button></div>
</form></div>
</main></body></html>"""


def _list(title, items, note=""):
    if not items:
        return ""
    rows = "".join(f"<li>{html.escape(i if isinstance(i, str) else (i['title'] + (' by ' + i['author'] if i.get('author') else '')))}</li>" for i in items[:100])
    return f'<div class="card"><h2>{title}</h2>{note}<ul>{rows}</ul></div>'


class App:
    """Shared between the web page and the sync loop."""

    def __init__(self, cfg, data, save, run_now, is_running, next_run):
        self.cfg, self.data, self.save = cfg, data, save
        self.run_now, self.is_running, self.next_run = run_now, is_running, next_run

    def render(self, saved=""):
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
        return PAGE.format(
            version=VERSION, status_pill=pill, last_line=html.escape(last),
            error=f'<div class="err">{html.escape(lr["error"])}</div>' if lr.get("error") else "",
            n_added=len(lr.get("added") or []), n_mon=len(lr.get("monitored") or []),
            n_unmon=len(lr.get("unmonitored") or []), n_unmatched=len(lr.get("unmatched") or []),
            next_line=html.escape(f"Next sync about {nxt}" if nxt and not running else ""),
            run_disabled="disabled" if running else "", run_label="Syncing…" if running else "Run now",
            lists=lists,
            ck_audio="checked" if "audiobook" in self.cfg.media_types else "",
            ck_ebook="checked" if "ebook" in self.cfg.media_types else "",
            ck_search="checked" if self.cfg.search_on_monitor else "",
            ck_unmon="checked" if self.cfg.unmonitor_read else "",
            saved=html.escape(saved))

    def update_settings(self, form: dict) -> str:
        media = [m for m in ("audiobook", "ebook") if m in form.get("media", [])]
        if not media:
            return "Pick at least one format."
        settings = {"media_types": media, "search_on_monitor": "search" in form,
                    "unmonitor_read": "unmonitor" in form}
        self.data["settings"] = settings
        apply_settings(self.cfg, settings)
        self.save()
        return "Saved. Used from the next sync."


def apply_settings(cfg, settings: dict):
    """Settings saved on the status page take priority over .env."""
    if settings.get("media_types"):
        cfg.media_types = [m for m in settings["media_types"] if m in ("audiobook", "ebook")] or cfg.media_types
    for key in ("search_on_monitor", "unmonitor_read"):
        if key in settings:
            setattr(cfg, key, bool(settings[key]))


def serve(app: App, port: int):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, body: str, status=200, ctype="text/html; charset=utf-8"):
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.startswith("/health"):
                return self._send("ok", ctype="text/plain")
            if self.path.startswith("/api/status"):
                return self._send(json.dumps({"running": app.is_running(), "last_run": app.data.get("last_run")}),
                                  ctype="application/json")
            if self.path in ("/", "/index.html"):
                return self._send(app.render())
            self._send("Not found", 404, "text/plain")

        def do_POST(self):
            length = min(int(self.headers.get("Content-Length") or 0), 10_000)
            form = parse_qs(self.rfile.read(length).decode())
            if self.path == "/run":
                app.run_now()
            elif self.path == "/settings":
                msg = app.update_settings(form)
                return self._send(app.render(saved=msg))
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    log.info(f"Status page on port {port}")
    server.serve_forever()
