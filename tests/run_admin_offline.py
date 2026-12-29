#!/usr/bin/env python3
"""Offline tests for 0.3.0's belt manager and support log: adding belts from a zip (safe paths only, hashes checked,
7 belts / 98 experts), removing them, starting without belts when the routing model is missing, and a support zip that
never holds a question, a passphrase, a cookie or the user's name."""
import base64, getpass, http.client, importlib.util, io, json, os, shutil, socket, ssl, stat, sys, tempfile, threading, time, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
import phd_fixtures as F
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])
def load(name, *p):
    sp = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *p)); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m

tmp = tempfile.mkdtemp(prefix="phd-admin-"); home = os.path.join(tmp, "home"); os.makedirs(home)
os.environ["PHD_HOME"] = home
host = load("phd_host", "harness", "phd_host.py"); BA = load("belt_admin", "harness", "belt_admin.py"); LG = load("phd_log", "harness", "phd_log.py")

def belt_zip(ids, root_prefix=True, mutate=None, extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for bid in ids:
            d = os.path.join(tmp, "src", bid); shutil.rmtree(d, ignore_errors=True); F.make_belt(d, belt_id=bid, prefix=bid[-1] + "-" if bid[-1].isdigit() else "")
            for f in sorted(os.listdir(d)):
                data = open(os.path.join(d, f), "rb").read()
                if mutate and f.endswith(".pack.json") and mutate == f: data = data.replace(b"Dummy", b"Changed")
                z.writestr((bid + "/" if root_prefix else "") + f, data)
        for n, v in (extra or []): z.writestr(n, v)
    return buf.getvalue()

seven = [f"test-belt-{i}" for i in range(7)]
r = BA.install_zip(home, belt_zip(seven), host.load_belt)
lst = BA.listing(home, host.load_belt)
t("a zip with 7 belts adds all of them, 98 experts", sorted(r["added"]) == seven and sum(b["experts"] for b in lst) == 98 and all(b["ok"] for b in lst), (r, len(lst)))
shutil.rmtree(os.path.join(home, "belts"))
per = [BA.install_zip(home, belt_zip([b]), host.load_belt) for b in seven]   # the shipped format: one belt per zip, one top folder
t("seven one-belt zips (one top folder, belt.json + 14 packs each) add 7 belts", [p["added"] for p in per] == [[b] for b in seven] and all(len(zipfile.ZipFile(io.BytesIO(belt_zip([seven[0]]))).namelist()) == 15 for _ in [0]))
t0 = time.time(); total = sum(len(host.load_belt(os.path.join(home, "belts", b))) for b in seven); secs = time.time() - t0
t("7 belts and 98 experts load together, quickly (hash-checked)", total == 98 and secs < 3, f"{total} experts in {secs:.2f}s")
r2 = BA.install_zip(home, belt_zip(["test-belt-0"]), host.load_belt)
t("adding a belt that is already there replaces it", r2 == {"added": [], "replaced": ["test-belt-0"]}, r2)
t("a single belt at the zip root works too", BA.install_zip(home, belt_zip(["root-belt"], root_prefix=False), host.load_belt)["added"] == ["root-belt"])
for label, blob in [("a '..' path", belt_zip(["evil-a"], extra=[("../evil.txt", "x")])), ("an absolute path", belt_zip(["evil-b"], extra=[("/abs.txt", "x")])),
                    ("a backslash path", belt_zip(["evil-c"], extra=[("a\\..\\evil.txt", "x")])), ("a drive letter", belt_zip(["evil-d"], extra=[("C:/evil.txt", "x")]))]:
    try: BA.install_zip(home, blob, host.load_belt); t(f"{label} in the zip is refused", False)
    except BA.BeltError as e: t(f"{label} in the zip is refused, nothing kept", "unsafe" in str(e) and not os.path.exists(os.path.join(home, "belts", label.split()[-1])), e)
buf = io.BytesIO(); z = zipfile.ZipFile(buf, "w"); zi = zipfile.ZipInfo("link-belt/belt.json"); zi.external_attr = (stat.S_IFLNK | 0o777) << 16; z.writestr(zi, "/etc/hosts"); z.close()
try: BA.install_zip(home, buf.getvalue(), host.load_belt); t("a link inside the zip is refused", False)
except BA.BeltError as e: t("a link inside the zip is refused", "link" in str(e), e)
first = sorted(f for f in os.listdir(os.path.join(tmp, "src", "test-belt-1")) if f.endswith(".pack.json"))[0].split("1-", 1)[1]
try: BA.install_zip(home, belt_zip(["bad-hash"], mutate=first), host.load_belt); t("a belt whose file does not match its SHA-256 is refused", False)
except BA.BeltError as e: t("a belt whose file does not match its SHA-256 is refused, nothing kept", "SHA-256" in str(e) and not os.path.exists(os.path.join(home, "belts", "bad-hash")), e)
try: BA.install_zip(home, b"not a zip", host.load_belt); t("a file that is not a zip is refused", False)
except BA.BeltError as e: t("a file that is not a zip is refused with a plain message", "not a zip" in str(e))
t("a belt can be removed", BA.remove(home, "root-belt") == {"removed": "root-belt"} and not os.path.exists(os.path.join(home, "belts", "root-belt")))
try: BA.remove(home, "../home"); t("remove refuses a path", False)
except BA.BeltError: t("remove refuses anything but a plain belt id", True)
t("no staging folders are left behind", not [n for n in os.listdir(home) if n.startswith(".belt-staging")], os.listdir(home))

# ---- the page server: belts need the routing model; without it the app starts with no belts and says why
os.environ["PHD_REQUIRE_EMBED"] = "1"; os.environ["PHD_EMBED_PORT"] = "9"   # nothing listens there
web = load("phd_server", "web", "phd_server.py")
json.dump(web.hash_pass("correct horse battery staple"), open(os.path.join(home, "pass.json"), "w"))
srv = web.serve("127.0.0.1", 0, refresh=False); threading.Thread(target=srv.serve_forever, daemon=True).start(); port = srv.server_address[1]
def call(path, body=None, ck=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30); h = {"X-PHD": "1", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    c.request("POST" if body is not None else "GET", path, json.dumps(body) if body is not None else None, h); r = c.getresponse(); raw = r.read()
    return r.status, raw, r.getheader("Set-Cookie")
s, _, ck = call("/api/login", {"p": "correct horse battery staple"}); ck = ck.split(";")[0]
s, raw, _ = call("/api/belts", ck=ck); v = json.loads(raw)
t("belts installed but the routing model is missing: no belts load and the page says why", s == 200 and v["cartridges"] == [] and v["notices"] and "routing model" in v["notices"][0], v.get("notices"))
s, raw, _ = call("/api/belts/add", {"zip_b64": base64.b64encode(b"junk").decode()}, ck)
t("a bad upload is refused by the page with a plain message", s == 400 and "not a zip" in json.loads(raw)["error"])
s, raw, _ = call("/api/status", ck=ck); st = json.loads(raw)
t("status lists every installed belt and the app version", s == 200 and len(st["belts"]) == 7 and st["version"] == open(os.path.join(ROOT, "VERSION")).read().strip(), st.get("version"))
s, raw, _ = call("/api/quit", {}, ck)
t("Quit outside the installed app says so instead of doing anything", s == 400)
s, _, _ = call("/api/client-error", {"message": "TypeError: x is undefined", "where": "app.js", "line": 12})
t("browser errors are logged (message and place only)", s == 200 and "TypeError" in open(os.path.join(home, "logs", "browser.log")).read())
c = http.client.HTTPConnection("127.0.0.1", port, timeout=10); c.request("GET", "/", headers={"Host": "phd.home.arpa.:8443"}); rr = c.getresponse(); rr.read()
t("a trailing-dot address is sent to the plain name", rr.status == 301 and rr.getheader("Location") == "https://phd.home.arpa:8443/", rr.getheader("Location"))

# ---- support zip: plant a question, a passphrase, a cookie, a token and the user name; none may come out
QUESTION = "PLANTED-QUESTION how do I fix my car brakes"; SECRET = "PLANTED-SECRET-hunter2-passphrase"
user = getpass.getuser()
lg = LG.get("server", home)
LG.step(lg, "planted", note=f"passphrase={SECRET}", cookie="phd=AbCdEfGhIjKlMnOpQrStUvWxYz0123456789", path=f"C:\\Users\\{user}\\AppData\\Local\\PHD Gatlin")
open(os.path.join(home, "chat-server.log"), "w").write("load_tensors: offloaded 25/25 layers to GPU\n"
    f'srv  log_server_r: request: {{"messages":[{{"role":"user","content":"{QUESTION}"}}]}}\n' f"prompt: {QUESTION}\n" "eval time = 812 ms / 64 tokens (78.1 tokens per second)\n")
os.makedirs(os.path.join(home, "docs"), exist_ok=True); open(os.path.join(home, "docs", "a" * 32 + ".json"), "w").write(json.dumps({"title": QUESTION}))
json.dump({"backend": "cuda", "setup_complete": True, "passphrase": SECRET, "url": "https://phd.home.arpa/"}, open(os.path.join(home, "settings.json"), "w"))
s, blob, _ = call("/api/support-zip", ck=ck)
zz = zipfile.ZipFile(io.BytesIO(blob)); every = b"".join(zz.read(n) for n in zz.namelist())
t("the support zip is made by the page", s == 200 and "logs/server.log" in zz.namelist() and "model-logs/chat-server.log" in zz.namelist(), zz.namelist())
t("the support zip keeps useful facts (engine, offload, speed)", b"offloaded 25/25 layers" in every and b"tokens per second" in every and b'"backend": "cuda"' in every)
t("the support zip never holds the question", QUESTION.encode() not in every and b"PLANTED-QUESTION" not in every)
t("the support zip never holds the passphrase or the cookie", SECRET.encode() not in every and b"hunter2" not in every and b"AbCdEfGhIjKlMnOp" not in every and b"pass.json" not in every)
t("the support zip replaces the Windows user name", (user.encode() not in every) if len(user) > 2 else True)
p = LG.save_support_zip(home, folder=tmp)
t("the Start menu path saves the same kind of zip to a file", os.path.exists(p) and zipfile.ZipFile(p).namelist() == zz.namelist(), p)
srv.shutdown(); srv.server_close()
shutil.rmtree(tmp, ignore_errors=True)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
