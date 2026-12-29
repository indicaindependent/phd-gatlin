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

HOME = os.path.expanduser(os.environ.get("PHD_HOME", "~/.phd-gatlin"))
SESSION_SECS = 30 * 86400
SESS = {}; LOCK = threading.Lock()
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/styles.css": ("styles.css", "text/css; charset=utf-8"),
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
def load_all():
    cs, errors = [], []
    bdir = os.path.join(HOME, "belts")
    for name in sorted(os.listdir(bdir)) if os.path.isdir(bdir) else []:
        f = os.path.join(bdir, name)
        try:
            if os.path.isfile(os.path.join(f, "belt.json")): cs += host.load_belt(f)
            elif any(x.endswith(".pack.json") for x in os.listdir(f)): cs += host.load_pin0_magazine(f)
        except (host.LoadError, OSError, ValueError, KeyError) as e:
            errors.append(f"{name}: {e}")
    return cs, errors

class State:
    belts = None; errors = []; update = {"status": "not run"}
    @classmethod
    def reload(cls):
        cs, errs = load_all()
        cls.belts = host.Belts(cs); cls.errors = errs

def belt_view():
    out = []
    for c in State.belts.C:
        st, exp = host.ttl(c)
        out.append({"belt": c.get("_belt"), "belt_title": c.get("_belt_title"), "slot": c["slot"], "id": c["cartridge_id"], "title": c["title"], "purpose": c["purpose"],
                    "care": c.get("care_level"), "risk": c.get("risk"), "stack": c.get("stack"), "state": st, "expires": exp})
    return {"cartridges": out, "errors": State.errors, "update": State.update}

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
        if n > 2_000_000: raise ValueError("too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in STATIC:
            f, ct = STATIC[p]
            try: return self.send(200, open(os.path.join(HERE, "static", f), "rb").read(), ct)
            except OSError: return self.send(404, b"not found", "text/plain")
        if p == "/api/me": return self.j(200 if self.sess() else 401, {"signed_in": bool(self.sess())})
        s = self.sess()
        if not s: return self.j(401, {"error": "sign in"})
        if p == "/api/belts": return self.j(200, belt_view())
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
        if p == "/api/login":
            time.sleep(0.4)
            if not check_pass(str(b.get("p", ""))): return self.j(401, {"error": "wrong passphrase"})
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
                try: return self.j(200, host.turn(0, m, s["state"]))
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
        except ValueError as e:
            return self.j(400, {"error": str(e)})
        except Exception as e:
            return self.j(502, {"error": "the local model did not answer: " + type(e).__name__})
        return self.j(404, {"error": "not found"})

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
