#!/usr/bin/env python3
"""Offline tests for the PHD Gatlin web server: sign-in, cross-site refusal, chat, belts with SMART TTL states,
documents (save, list, read, make from notes, delete) and path safety. Stub models, no GPU."""
import http.cookiejar, importlib.util, json, os, shutil, sys, tempfile, threading, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import phd_fixtures as F
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])

stubs = F.start_stubs()
home = tempfile.mkdtemp(prefix="phd-home-"); os.environ["PHD_HOME"] = home
F.make_belt(os.path.join(home, "belts", "home-front"))
os.makedirs(os.path.join(home, "belts", "broken")); open(os.path.join(home, "belts", "broken", "belt.json"), "w").write("{not json")
sp = importlib.util.spec_from_file_location("phd_server", os.path.join(ROOT, "web", "phd_server.py")); S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)
json.dump(S.hash_pass("correct horse battery"), open(os.path.join(home, "pass.json"), "w"))
srv = S.serve("127.0.0.1", 0); threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
jar = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

def call(path, body=None, xphd=True, origin=None):
    h = {"Content-Type": "application/json"}
    if xphd: h["X-PHD"] = "1"
    if origin: h["Origin"] = origin
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(), headers=h, method="GET" if body is None else "POST")
    try:
        r = op.open(req, timeout=30); raw = r.read(); return r.status, (json.loads(raw) if raw[:1] in b"{[" else raw), dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read(); return e.code, (json.loads(raw) if raw[:1] in b"{[" else raw), dict(e.headers)

s, b, h = call("/"); t("page is served with a strict CSP", s == 200 and b"PHD Gatlin" in b and "script-src 'self'" in h.get("Content-Security-Policy", ""), h)
s, b, _ = call("/api/belts"); t("belts need sign-in", s == 401)
s, b, _ = call("/api/login", {"p": "wrong one"}); t("a wrong passphrase is refused", s == 401)
s, b, _ = call("/api/login", {"p": "correct horse battery"}, xphd=False); t("a request without the X-PHD header is refused", s == 403)
s, b, _ = call("/api/login", {"p": "correct horse battery"}, origin="https://evil.example"); t("a cross-site Origin is refused", s == 403)
s, b, h = call("/api/login", {"p": "correct horse battery"})
ck = h.get("Set-Cookie", "")
t("sign-in sets an HttpOnly, SameSite=Strict, 30-day cookie", s == 200 and "HttpOnly" in ck and "SameSite=Strict" in ck and "Max-Age=2592000" in ck, ck)
s, b, _ = call("/api/belts")
t("belts list 14 experts with TTL states", s == 200 and len(b["cartridges"]) == 14 and {c["state"] for c in b["cartridges"]} >= {"FRESH", "EXPIRED"}, b if s != 200 else len(b["cartridges"]))
t("a broken belt is reported, not fatal", s == 200 and any("broken" in e for e in b["errors"]), b.get("errors") if s == 200 else b)
s, b, _ = call("/api/chat", {"m": "A caller wants gift cards for my grandson's bail. Scam?"})
t("chat answers through the expert host", s == 200 and b["cartridges"] == ["scam-shield"] and "STUB ANSWER" in b["out"], b)
s, b, _ = call("/api/chat", {"m": "My landlord gave me an eviction notice"})
t("an expired expert still answers, with the refresh warning", s == 200 and "STUB ANSWER" in b["out"] and "expired on" in b["out"], b)
s, d, _ = call("/api/make-doc", {"text": "Caller asked for gift cards. I want the bank to flag my account.", "kind": "letter", "experts": ["scam-shield"]})
t("make-doc turns notes into a titled, sectioned document", s == 200 and d["title"] == "Letter to my bank" and len(d["sections"]) == 2 and d["format"] == "phd-doc/1", d)
d["sections"][0]["body"] += " Edited."; s, d2, _ = call("/api/docs", d)
t("saving keeps the id and adds a revision", s == 200 and d2["id"] == d["id"] and len(d2["revisions"]) == 2 and d2["sections"][0]["body"].endswith("Edited."), d2)
s, b, _ = call("/api/docs"); t("documents are listed", s == 200 and b["docs"][0]["id"] == d["id"])
s, b, _ = call("/api/docs/" + d["id"]); t("a document can be read back", s == 200 and b["title"] == "Letter to my bank")
s, b, _ = call("/api/docs", {"id": "../../pass", "title": "x"}); t("a path-like document id is refused", s == 400, b)
s, b, _ = call("/api/docs/../pass.json"); t("no path escape through the docs URL", s == 404)
s, b, _ = call("/api/docs/delete", {"id": d["id"]}); s2, b2, _ = call("/api/docs/" + d["id"]); t("a document can be deleted", s == 200 and s2 == 404)
s, b, _ = call("/api/logout", {}); s2, _, _ = call("/api/belts"); t("sign-out ends the session", s == 200 and s2 == 401)

srv.shutdown(); [x.shutdown() for x in stubs]; shutil.rmtree(home, ignore_errors=True)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
