"""PHD Gatlin web server: the chat page, the belts, notes and documents. Local only.

Environment:
  PHD_HOME   data folder (belts/, docs/, pass.json). Default: ~/.phd-gatlin
  PHD_BIND   address to listen on (default 127.0.0.1). PHD_PORT (default 8470).
  PHD_SECURE_COOKIE=1 when served over HTTPS (behind the front door).
  PHD_CHAT_PORT / PHD_EMBED_PORT: the local model servers (see harness/phd_host.py).
Sign-in: one passphrase per PC (set with web/setpass.py). A sign-in lasts 30 days on that browser, so PHD does not ask again
for every action; it takes no actions that need a second yes (no app building, no deleting outside its own documents).
"""
import base64, hashlib, hmac, http.cookies, importlib.util, json, os, re, secrets, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
_sp = importlib.util.spec_from_file_location("phd_host", os.path.join(ROOT, "harness", "phd_host.py")); host = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(host)
_su = importlib.util.spec_from_file_location("belt_update", os.path.join(ROOT, "harness", "belt_update.py")); updater = importlib.util.module_from_spec(_su); _su.loader.exec_module(updater)
def _mod(name, *path):
    sp = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path)); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
plog = _mod("phd_log", "harness", "phd_log.py"); belts_admin = _mod("belt_admin", "harness", "belt_admin.py")

HOME = os.path.expanduser(os.environ.get("PHD_HOME", "~/.phd-gatlin"))
SESSION_SECS = 30 * 86400
SESS = {}; LOCK = threading.Lock()
BODY_MAX = {"/api/belts/add": 42_000_000}
# Hooks set by the Windows launcher (None when the server runs on its own, e.g. in tests):
ON_QUIT = None        # stop the model servers this app started, then exit
ENGINE_CHECK = None   # test Intel/AMD graphics (Vulkan) against the processor, switch only if faster
START_EMBED = None    # start the embedder after it has been downloaded; returns True when it answers
def LOG(): return plog.get("server", HOME)
STATIC = {"/theme.css": ("theme.css", "text/css; charset=utf-8"), "/fonts/AtkinsonHyperlegibleNext.ttf": ("fonts/AtkinsonHyperlegibleNext.ttf", "font/ttf"),
          "/fonts/Fraunces.ttf": ("fonts/Fraunces.ttf", "font/ttf"), "/fonts/JetBrainsMono.ttf": ("fonts/JetBrainsMono.ttf", "font/ttf"), "/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/styles.css": ("styles.css", "text/css; charset=utf-8"),
          "/favicon.svg": ("favicon.svg", "image/svg+xml")}
CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
DOC_ID = re.compile(r"^[0-9a-f]{32}$")

# ---------------------------------------------------------------- passphrase
def hash_pass(p, salt=None):
    salt = salt or secrets.token_bytes(16)
    return {"alg": "pbkdf2-sha256", "iter": 600000, "salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(hashlib.pbkdf2_hmac("sha256", p.encode(), salt, 600000)).decode()}

def check_pass(p):
    try: rec = json.load(open(os.path.join(HOME, "pass.json")))
    except (OSError, ValueError): return False
    h = hashlib.pbkdf2_hmac("sha256", p.encode(), base64.b64decode(rec["salt"]), int(rec["iter"]))
    return hmac.compare_digest(base64.b64encode(h).decode(), rec["hash"])

# ---------------------------------------------------------------- belts
def off_file(): return os.path.join(HOME, "belts-off.json")
def belts_off():
    """Belts that stay in the drum but are switched off."""
    try: v = json.load(open(off_file(), encoding="utf-8")); return {str(x) for x in v} if isinstance(v, list) else set()
    except (OSError, ValueError): return set()
def set_belts(ids, on):
    known = {b["id"] for b in belts_admin.listing(HOME, host.load_belt)}
    if not ids or not set(ids) <= known: raise ValueError("No such belt.")
    off = belts_off() & known; off = off - set(ids) if on else off | set(ids)
    tmp = off_file() + ".tmp"; json.dump(sorted(off), open(tmp, "w", encoding="utf-8")); os.replace(tmp, off_file())
def belt_detail(bid):
    """Everything the belt window shows: the belt and its 14 experts, straight from the checked files on this PC."""
    if not belts_admin.BELT_ID.match(bid): return None
    f = os.path.join(HOME, "belts", bid)
    if not os.path.isfile(os.path.join(f, "belt.json")): return None
    meta = json.load(open(os.path.join(f, "belt.json"), encoding="utf-8")); out = []
    for c in host.load_belt(f):
        st, exp = host.ttl(c)
        out.append({"id": c["cartridge_id"], "slot": c["slot"], "title": c["title"], "purpose": c["purpose"], "covers": c["scope_in"], "not_covered": c["scope_out"], "signals": c["signals"],
                    "state": st, "expires": exp, "sources": c.get("sources") or [], "brief": c["brief_md"]})
    return {"id": bid, "title": meta.get("title"), "version": meta.get("version"), "license": meta.get("license"), "on": bid not in belts_off(), "experts": out}
def load_all():
    cs, errors = [], []
    bdir = os.path.join(HOME, "belts")
    off = belts_off()
    for name in sorted(os.listdir(bdir)) if os.path.isdir(bdir) else []:
        f = os.path.join(bdir, name)
        if name in off or name.startswith(".") or name.endswith(".old"): continue
        try:
            if os.path.isfile(os.path.join(f, "belt.json")): new = host.load_belt(f)
            elif any(x.endswith(".pack.json") for x in os.listdir(f)): new = host.load_pin0_magazine(f)
            else: continue
            ids = [c["cartridge_id"] for c in new]; have = {c["cartridge_id"]: c.get("_belt_title") for c in cs}; same = [i for i in ids if i in have]
            if same or len(ids) != len(set(ids)):   # never let one belt stop the app from starting
                errors.append(f"{name}: expert id {same[0]!r} is already used by {have[same[0]]}. Every expert needs its own id." if same else f"{name}: the belt uses one expert id twice."); continue
            cs += new
        except (host.LoadError, OSError, ValueError, KeyError) as e:
            errors.append(f"{name}: {e}")
    return cs, errors

def embed_ready():
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{host.EMBED_PORT}/health", timeout=2) as r: return r.status == 200
    except Exception:
        return False
def embed_file():
    try: name = json.load(open(os.path.join(ROOT, "windows", "components.json")))["models"]["embed"]["name"]
    except (OSError, ValueError, KeyError): name = "embeddinggemma-300M-Q8_0.gguf"
    return os.path.join(HOME, "models", name)
class State:
    belts = None; errors = []; update = {"status": "not run"}; notices = []; embed = {"status": "unknown"}; engine = {"status": "idle"}
    _reload_lock = threading.Lock()
    @classmethod
    def reload(cls):
        host.VEC_FILE = os.path.join(HOME, "belt-vectors.json")
        with cls._reload_lock:   # one reload at a time: a slow one must not overwrite a newer one (e.g. after a belt is removed)
            cls._reload()
    @classmethod
    def _reload(cls):
        cs, errs = load_all()
        cls.notices = []
        if cs and os.environ.get("PHD_REQUIRE_EMBED") == "1" and not embed_ready():
            # Belts need the small routing model. Without it the app still starts, with no belts, and says why.
            if cls.embed.get("status") not in ("downloading", "starting"): cls.notices.append("Belts are installed, but the small routing model they need is not running, so PHD Gatlin started without belts. "
                               "Open Belts and choose Download routing model." if not os.path.exists(embed_file()) else
                               "Belts are installed, but the small routing model did not start, so PHD Gatlin started without belts. Save a log for support and send it.")
            cs = []
        cls.belts = host.Belts(cs); cls.errors = errs
        try: plog.step(LOG(), "belts.reload", experts=len(cs), errors=len(errs), notices=len(cls.notices))
        except Exception: pass

def belt_view():
    out = []
    for c in State.belts.C:
        st, exp = host.ttl(c)
        out.append({"belt": c.get("_belt"), "belt_title": c.get("_belt_title"), "slot": c["slot"], "id": c["cartridge_id"], "title": c["title"], "purpose": c["purpose"],
                    "care": c.get("care_level"), "risk": c.get("risk"), "stack": c.get("stack"), "state": st, "expires": exp})
    return {"cartridges": out, "errors": State.errors, "update": State.update, "notices": State.notices, "embed": State.embed}
def status_view():
    off = belts_off()
    try: cfg = json.load(open(os.path.join(HOME, "settings.json")))
    except (OSError, ValueError): cfg = {}
    return {"version": plog.version(), "engine": cfg.get("backend"), "engine_offer": cfg.get("engine_offer"), "upgraded_from": cfg.get("upgraded_from"),
            "notices": State.notices + list(cfg.get("notices") or []), "embed": State.embed, "can_quit": ON_QUIT is not None,
            "engine_check": State.engine, "engine_result": cfg.get("engine_result"), "can_check_engine": ENGINE_CHECK is not None,
            "belts": [dict(b, on=b["id"] not in off) for b in belts_admin.listing(HOME, host.load_belt)]}
def _embed_download():
    """Download the routing model once (SHA-256 pinned), then start it and load the belts. Runs in a thread."""
    try:
        setup = _mod("phd_setup", "windows", "phd_setup.py")
        e = json.load(open(os.path.join(ROOT, "windows", "components.json")))["models"]["embed"]
        os.makedirs(os.path.join(HOME, "models"), exist_ok=True)
        t0 = time.time(); State.embed = {"status": "downloading", "done": 0, "size": e.get("size")}
        setup.download(e["url"], embed_file(), e["sha256"], e.get("size"), progress=lambda d, n: State.embed.update(done=d, size=n))
        plog.step(LOG(), "embed.downloaded", seconds=round(time.time() - t0, 1), bytes=os.path.getsize(embed_file()))
        State.embed = {"status": "starting"}
        ok = START_EMBED() if START_EMBED else embed_ready()
        if ok: State.reload()   # load the belts BEFORE saying "ready", so nobody reads the belt list in between
        State.embed = {"status": "ready" if ok else "not running"}
    except Exception as ex:
        State.embed = {"status": "error", "error": str(ex)[:300]}
        plog.fail(LOG(), "embed.download_failed", ex)

def refresh_on_open(**kw):
    """Runs once at start, in the background: SMART TTL auto-refresh when online (never blocks the page)."""
    res = updater.check_and_update(HOME, host.load_belt, **kw)
    State.update = res
    if res.get("updated"): State.reload()
    return res

# ---------------------------------------------------------------- documents (phd-doc/1, one JSON file each)
def docs_dir():
    d = os.path.join(HOME, "docs"); os.makedirs(d, exist_ok=True); return d

def md_to_sections(md):
    title, secs, cur = None, [], None
    for line in md.splitlines():
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m and len(m.group(1)) == 1 and title is None: title = m.group(2).strip(); continue
        if m: cur = {"heading": m.group(2).strip(), "body": ""}; secs.append(cur); continue
        if cur is None: cur = {"heading": "", "body": ""}; secs.append(cur)
        cur["body"] += line + "\n"
    for s in secs: s["body"] = s["body"].strip()
    return title or "Untitled document", [s for s in secs if s["heading"] or s["body"]]

def save_doc(d):
    did = d.get("id") or uuid.uuid4().hex
    if not DOC_ID.match(did): raise ValueError("bad document id")
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    path = os.path.join(docs_dir(), did + ".json")
    old = json.load(open(path)) if os.path.exists(path) else {}
    secs = [{"heading": str(s.get("heading", ""))[:300], "body": str(s.get("body", ""))[:100000]} for s in (d.get("sections") or [])][:200]
    hist = (old.get("revisions") or []) + [{"at": now}]
    doc = {"format": "phd-doc/1", "id": did, "title": str(d.get("title") or "Untitled document")[:300], "type": str(d.get("type") or "document")[:40],
           "sections": secs, "sources": [str(s)[:500] for s in (d.get("sources") or [])][:50], "experts": [str(x)[:60] for x in (d.get("experts") or old.get("experts") or [])][:10],
           "created_at": old.get("created_at", now), "updated_at": now, "revisions": hist[-50:]}
    tmp = path + ".tmp"; json.dump(doc, open(tmp, "w"), indent=1); os.replace(tmp, path)
    return doc

def list_docs():
    out = []
    for f in sorted(os.listdir(docs_dir())):
        if f.endswith(".json"):
            try: d = json.load(open(os.path.join(docs_dir(), f))); out.append({k: d[k] for k in ("id", "title", "type", "updated_at")})
            except (OSError, ValueError, KeyError): pass
    return sorted(out, key=lambda x: x["updated_at"], reverse=True)

MAKE_SYS = ("You turn notes or an expert's answer into a clear, well-structured document to keep, print or send. "
            "Use Markdown: one '# ' title line, then '## ' section headings and short paragraphs or lists. Keep every fact from the "
            "input; add nothing that is not supported. If it is a letter, include placeholders like [Your name] for missing details.")

def make_doc(text, kind, experts):
    md = host.chat([{"role": "system", "content": MAKE_SYS}, {"role": "user", "content": f"Document type: {kind}\n\nInput:\n{text}"}], max_tokens=1200, temperature=0.2)
    title, secs = md_to_sections(md)
    return save_doc({"title": title, "type": kind, "sections": secs, "experts": experts})

# ---------------------------------------------------------------- HTTP
class PageGone(Exception):
    """The person pressed Stop or closed the page."""
class H(BaseHTTPRequestHandler):
    server_version = "PHD"; sys_version = ""
    def log_message(self, *a): pass

    def sid(self):
        c = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return c["phd"].value if "phd" in c else None

    def sess(self):
        s = self.sid()
        with LOCK:
            v = SESS.get(s)
            if not v or v["exp"] < time.time(): SESS.pop(s, None); return None
            return v

    def send(self, code, body=b"", ctype="application/json", extra=()):
        if isinstance(body, str): body = body.encode()
        self.send_response(code)
        for k, v in [("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", CSP), ("X-Frame-Options", "DENY")] + list(extra):
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    def j(self, code, obj, extra=()): self.send(code, json.dumps(obj), "application/json", extra)

    def same_origin(self):
        o = self.headers.get("Origin")
        return self.headers.get("X-PHD") == "1" and (o is None or re.sub(r"^https?://", "", o) == self.headers.get("Host"))

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > BODY_MAX.get(self.path.split("?")[0], 2_000_000): raise ValueError("too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def dot_host(self):
        """Some browsers show phd.home.arpa. (trailing dot). Send them to the plain name."""
        h = self.headers.get("Host", "")
        name, _, port = h.partition(":")
        if name.endswith(".") and name.rstrip(".") == "phd.home.arpa":
            self.send_response(301); self.send_header("Location", "https://phd.home.arpa" + (":" + port if port and port != "443" else "") + self.path)
            self.send_header("Content-Length", "0"); self.end_headers(); return True
        return False
    def answer(self, m, s, b, t0):
        """One answer. With stream: true the page gets one JSON line per step, then the finished answer; otherwise one JSON reply."""
        stats = host.LIVE.stats = {}; live = bool(b.get("stream")); opened = [False]
        def line(o):
            if not opened[0]:
                self.send_response(200)
                for k, v in (("Content-Type", "application/x-ndjson"), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Content-Security-Policy", CSP), ("Connection", "close")): self.send_header(k, v)
                self.end_headers(); self.close_connection = True; opened[0] = True
            try: self.wfile.write(json.dumps(o).encode() + b"\n"); self.wfile.flush()
            except OSError: raise PageGone()
        host.LIVE.sink = line if live else None
        def log(event, **k): plog.step(LOG(), event, seconds=round(time.time() - t0, 2), experts=len(State.belts.C), **k)
        try:
            out = host.turn(0, m, s["state"], expert=str(b.get("expert") or "")[:64] or None, effort="medium" if b.get("think") else "low")
            out = dict(out, cut=bool(stats.get("cut")), seconds=round(time.time() - t0, 1)); log("chat.answered", kind=out.get("kind"), think=bool(b.get("think")), **stats)
            return line(dict(out, stage="done")) if live else self.j(200, out)
        except PageGone: log("chat.stopped"); return None
        except Exception as e:
            if not opened[0]: raise
            plog.fail(LOG(), "chat.failed", e)
            try: line({"stage": "error", "error": "The local model did not answer. Ask again; if it keeps happening, save a log for support."})
            except PageGone: pass
        finally: host.LIVE.sink = host.LIVE.stats = None

    def do_GET(self):
        if self.dot_host(): return
        p = self.path.split("?")[0]
        if p in STATIC:
            f, ct = STATIC[p]
            try: return self.send(200, open(os.path.join(HERE, "static", f), "rb").read(), ct)
            except OSError: return self.send(404, b"not found", "text/plain")
        if p == "/api/me": return self.j(200 if self.sess() else 401, {"signed_in": bool(self.sess())})
        s = self.sess()
        if not s: return self.j(401, {"error": "sign in"})
        if p == "/api/belts": return self.j(200, belt_view())
        if p == "/api/status": return self.j(200, status_view())
        if p == "/api/support-zip":
            blob = plog.support_zip(HOME, {"experts_loaded": len(State.belts.C), "embed": State.embed.get("status")})
            return self.send(200, blob, "application/zip", [("Content-Disposition", 'attachment; filename="PHD-Gatlin-support.zip"')])
        m = re.match(r"^/api/belts/([a-z0-9-]{1,64})$", p)
        if m:
            try: d = belt_detail(m.group(1))
            except Exception as e: return self.j(400, {"error": str(e)[:300]})
            return self.j(200, d) if d else self.j(404, {"error": "no such belt"})
        if p == "/api/docs": return self.j(200, {"docs": list_docs()})
        m = re.match(r"^/api/docs/([0-9a-f]{32})$", p)
        if m:
            f = os.path.join(docs_dir(), m.group(1) + ".json")
            return self.j(200, json.load(open(f))) if os.path.exists(f) else self.j(404, {"error": "no such document"})
        return self.j(404, {"error": "not found"})

    def do_POST(self):
        p = self.path.split("?")[0]
        try: b = self.body()   # read the body first, so a refusal never resets the connection mid-upload
        except (ValueError, json.JSONDecodeError): return self.j(400, {"error": "bad request"})
        if not self.same_origin(): return self.j(403, {"error": "cross-site request refused"})
        if p == "/api/client-error":   # browser errors: the message and where, never page content
            lg = plog.get("browser", HOME)
            plog.step(lg, "browser.error", message=str(b.get("message", ""))[:300], where=str(b.get("where", ""))[:120], line=b.get("line"))
            return self.j(200, {"ok": True})
        if p == "/api/login":
            time.sleep(0.4)
            if not check_pass(str(b.get("p", ""))):
                plog.step(LOG(), "signin.refused"); return self.j(401, {"error": "wrong passphrase"})
            plog.step(LOG(), "signin.ok")
            sid = secrets.token_urlsafe(32)
            with LOCK: SESS[sid] = {"exp": time.time() + SESSION_SECS, "state": {"_belts": State.belts}, "lock": threading.Lock()}
            ck = f"phd={sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_SECS}" + ("; Secure" if (os.environ.get("PHD_TLS_CERT") or os.environ.get("PHD_SECURE_COOKIE") == "1") else "")
            return self.j(200, {"ok": True}, [("Set-Cookie", ck)])
        s = self.sess()
        if not s: return self.j(401, {"error": "sign in"})
        if p == "/api/logout":
            with LOCK: SESS.pop(self.sid(), None)
            return self.j(200, {"ok": True}, [("Set-Cookie", "phd=; Path=/; Max-Age=0")])
        try:
            if p == "/api/chat":
                m = str(b.get("m", "")).strip()[:4000]
                if not m: return self.j(400, {"error": "empty message"})
                s["state"]["_belts"] = State.belts
                lk = s.setdefault("lock", threading.Lock())
                if not lk.acquire(timeout=120): return self.j(429, {"error": "busy: one message at a time"})
                t0 = time.time()
                try:
                    return self.answer(m, s, b, t0)
                finally: lk.release()
            if p == "/api/docs": return self.j(200, save_doc(b))
            if p == "/api/make-doc": return self.j(200, make_doc(str(b.get("text", ""))[:20000], str(b.get("kind", "document"))[:40], b.get("experts") or []))
            if p == "/api/docs/delete":
                did = str(b.get("id", ""))
                if not DOC_ID.match(did): return self.j(400, {"error": "bad document id"})
                f = os.path.join(docs_dir(), did + ".json")
                if os.path.exists(f): os.remove(f)
                return self.j(200, {"ok": True})
            if p == "/api/reload": State.reload(); return self.j(200, belt_view())
            if p == "/api/quit":
                if ON_QUIT is None: return self.j(400, {"error": "Quit is only available in the installed app."})
                plog.step(LOG(), "quit.requested"); threading.Timer(0.5, ON_QUIT).start(); return self.j(200, {"ok": True})
            if p == "/api/belts/add":
                import base64 as b64
                try: blob = b64.b64decode(str(b.get("zip_b64", "")), validate=True)
                except Exception: return self.j(400, {"error": "That upload was not readable."})
                try: res = belts_admin.install_zip(HOME, blob, host.load_belt)
                except belts_admin.BeltError as e:
                    plog.step(LOG(), "belts.add_refused", reason=str(e)[:200]); return self.j(400, {"error": str(e)})
                plog.step(LOG(), "belts.added", **res)
                if os.environ.get("PHD_REQUIRE_EMBED") == "1" and not os.path.exists(embed_file()) and State.embed.get("status") != "downloading":
                    State.embed = {"status": "downloading", "done": 0}; threading.Thread(target=_embed_download, daemon=True).start()
                State.reload(); return self.j(200, dict(res, **status_view(), view=belt_view()))
            if p == "/api/belts/set":
                ids = [str(x) for x in (b.get("ids") or [])][:200]; set_belts(ids, bool(b.get("on")))
                plog.step(LOG(), "belts.switched", ids=ids, on=bool(b.get("on"))); State.reload(); return self.j(200, dict(status_view(), view=belt_view()))
            if p == "/api/belts/remove":
                try: res = belts_admin.remove(HOME, str(b.get("id", "")))
                except belts_admin.BeltError as e: return self.j(400, {"error": str(e)})
                plog.step(LOG(), "belts.removed", id=res["removed"]); State.reload(); return self.j(200, dict(res, **status_view(), view=belt_view()))
            if p == "/api/engine/check":
                if ENGINE_CHECK is None: return self.j(400, {"error": "The graphics test is only available in the installed app."})
                if State.engine.get("status") == "running": return self.j(200, {"ok": True})
                def go():
                    State.engine = {"status": "running", "step": "starting"}
                    try: r = ENGINE_CHECK(lambda **k: State.engine.update(k)); State.engine = {"status": "done", **(r or {})}
                    except Exception as ex: State.engine = {"status": "done", "ok": False, "message": str(ex)[:200]}
                threading.Thread(target=go, daemon=True).start(); return self.j(200, {"ok": True})
            if p == "/api/embedder/download":
                if State.embed.get("status") not in ("downloading", "starting"): threading.Thread(target=_embed_download, daemon=True).start()
                return self.j(200, {"ok": True})
        except ValueError as e:
            return self.j(400, {"error": str(e)})
        except Exception as e:
            try: plog.fail(LOG(), "request.failed", e, path=p)
            except Exception: pass
            return self.j(502, {"error": "the local model did not answer: " + type(e).__name__})
        return self.j(404, {"error": "not found"})

def warm():
    """Read the fixed opening instructions once in the background, so the first question starts sooner. No user text."""
    try:
        sysm = host.HOUSE + "\n" + host.CARE["tool"] if State.belts and State.belts.C else host.GENERAL
        host._post(host.CHAT_PORT, "/v1/chat/completions", {"messages": [{"role": "system", "content": sysm}, {"role": "user", "content": "Hi"}], "max_tokens": 1, "cache_prompt": True})
    except Exception: pass

def serve(bind=None, port=None, refresh=True):
    State.reload()
    bdir = os.path.join(HOME, "belts")
    if refresh and os.path.isdir(bdir) and any(os.path.isdir(os.path.join(bdir, n)) for n in os.listdir(bdir)):   # no belt added: no belt request
        threading.Thread(target=refresh_on_open, daemon=True).start()
    srv = ThreadingHTTPServer((bind or os.environ.get("PHD_BIND", "127.0.0.1"), int(port if port is not None else os.environ.get("PHD_PORT", "8470"))), H)
    cert, key = os.environ.get("PHD_TLS_CERT"), os.environ.get("PHD_TLS_KEY")
    if cert and key:   # HTTPS on the local domain (phd.home.arpa), with the home.arpa-only local root
        import ssl
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.minimum_version = ssl.TLSVersion.TLSv1_2; ctx.load_cert_chain(cert, key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        os.environ.setdefault("PHD_SECURE_COOKIE", "1")
    return srv

if __name__ == "__main__":
    if not os.path.exists(os.path.join(HOME, "pass.json")): sys.exit("No passphrase yet. Run: python3 web/setpass.py")
    srv = serve(); print(f"PHD Gatlin on http://{srv.server_address[0]}:{srv.server_address[1]}/ ({len(State.belts.C)} experts loaded)")
    srv.serve_forever()
