#!/usr/bin/env python3
"""Offline tests for automatic belt refresh: a local HTTPS server (self-signed, trusted only by the test opener)
publishes a signed belt index. Signing uses the openssl CLI (Ed25519); verification is PHD's own pure-Python code."""
import datetime, hashlib, http.server, importlib.util, io, json, os, shutil, ssl, subprocess, sys, tempfile, threading, urllib.request, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import phd_fixtures as F
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])
def load(name):
    sp = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "harness", name + ".py")); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
E = load("ed25519_verify"); U = load("belt_update"); H = load("phd_host")
tmp = tempfile.mkdtemp(prefix="phd-upd-"); run = lambda *a: subprocess.run(a, check=True, capture_output=True)

# ---- keys and the pure-Python verifier against openssl
key = os.path.join(tmp, "k.pem"); run("openssl", "genpkey", "-algorithm", "ed25519", "-out", key)
pub = subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout[-32:]
def sign(data):
    f = os.path.join(tmp, "m.bin"); open(f, "wb").write(data)
    return subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", f], check=True, capture_output=True).stdout
msg = b"belts index test"; s = sign(msg)
t("Ed25519 verify accepts an openssl signature", E.verify(pub, msg, s))
t("Ed25519 verify rejects a changed message", not E.verify(pub, msg + b"!", s))
t("Ed25519 verify rejects a changed signature", not E.verify(pub, msg, s[:-1] + bytes([s[-1] ^ 1])))

# ---- HTTPS server with a self-signed cert
crt, ck = os.path.join(tmp, "c.pem"), os.path.join(tmp, "ck.pem")
run("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", ck, "-out", crt, "-days", "2", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1")
FILES = {}
class Srv(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = FILES.get(self.path)
        if b is None: self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Srv)
sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); sctx.load_cert_chain(crt, ck); srv.socket = sctx.wrap_socket(srv.socket, server_side=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"https://127.0.0.1:{srv.server_address[1]}"
cctx = ssl.create_default_context(cafile=crt); opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=cctx))

def belt_zip(version, tamper=None, traversal=False):
    d = os.path.join(tmp, "src-" + version); shutil.rmtree(d, ignore_errors=True); F.make_belt(d, belt_id="home-front")
    b = json.load(open(os.path.join(d, "belt.json"))); b["version"] = version; json.dump(b, open(os.path.join(d, "belt.json"), "w"))
    if tamper: open(os.path.join(d, tamper), "a").write(" ")
    buf = io.BytesIO(); z = zipfile.ZipFile(buf, "w")
    for f in sorted(os.listdir(d)): z.write(os.path.join(d, f), "home-front/" + f)
    if traversal: z.writestr("home-front/../evil.txt", "x")
    z.close(); return buf.getvalue()
SERIAL = [0]
def publish(entries, sig_ok=True, serial=None, expires_days=20, kid=None):
    if serial is None: SERIAL[0] += 1; serial = SERIAL[0]
    exp = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=expires_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    idx = json.dumps({"format": "phd-belts-index/1", "key_id": kid or U.key_id(pub), "serial": serial, "expires_at": exp, "published_at": "2026-12-25T19:00:00Z", "belts": entries}).encode()
    FILES["/belts-index.json"] = idx; FILES["/belts-index.json.sig"] = sign(idx) if sig_ok else bytes(64)
def entry(version, blob, name):
    FILES["/" + name] = blob; return {"belt_id": "home-front", "version": version, "url": BASE + "/" + name, "sha256": hashlib.sha256(blob).hexdigest()}
home = os.path.join(tmp, "home"); F.make_belt(os.path.join(home, "belts", "home-front"), belt_id="home-front")
b0 = json.load(open(os.path.join(home, "belts", "home-front", "belt.json"))); b0["version"] = "2026.12.01"; json.dump(b0, open(os.path.join(home, "belts", "home-front", "belt.json"), "w"))
cur = lambda: json.load(open(os.path.join(home, "belts", "home-front", "belt.json")))["version"]
go = lambda **kw: U.check_and_update(home, H.load_belt, index_url=BASE + "/belts-index.json", pubkey_hex=pub.hex(), opener=opener, **kw)

r = U.check_and_update(home, H.load_belt, index_url=BASE + "/belts-index.json", pubkey_hex="", opener=opener)
t("no publisher key in the build: updates are off and nothing is fetched", r["status"] == "disabled" and cur() == "2026.12.01", r)
r = U.check_and_update(home, H.load_belt, index_url="https://127.0.0.1:9/belts-index.json", pubkey_hex=pub.hex(), opener=opener)
t("offline: says nothing, changes nothing", r["status"] == "offline" and not r["notices"] and cur() == "2026.12.01", r)
r = U.check_and_update(home, H.load_belt, index_url="http://example.org/belts-index.json", pubkey_hex=pub.hex())
t("a non-HTTPS update URL is refused", r["status"] == "error" and "HTTPS" in r["notices"][0], r)
publish([entry("2026.12.25", belt_zip("2026.12.25"), "b1.zip")], sig_ok=False); r = go()
t("an unsigned or wrongly signed list is refused; the current belt stays", r["status"] == "error" and "not signed" in r["notices"][0] and cur() == "2026.12.01", r)
e = entry("2026.12.25", belt_zip("2026.12.25"), "b2.zip"); e["sha256"] = "0" * 64; publish([e]); r = go()
t("a download that doesn't match the signed SHA-256 is refused", r["status"] == "error" and "SHA-256" in r["notices"][0] and cur() == "2026.12.01", r)
publish([entry("2026.12.25", belt_zip("2026.12.25", traversal=True), "b3.zip")]); r = go()
t("an archive with a path escape is refused", r["status"] == "error" and "unsafe name" in r["notices"][0] and cur() == "2026.12.01", r)
publish([entry("2026.12.25", belt_zip("2026.12.25", tamper="scam-shield.pack.json"), "b4.zip")]); r = go()
t("a belt whose cartridge doesn't match belt.json is refused", r["status"] == "error" and "SHA-256" in r["notices"][0] and cur() == "2026.12.01", r)
publish([entry("2026.12.25", belt_zip("2026.12.25"), "b5.zip")]); r = go()
arch = os.path.join(home, "belts-archive")
t("a newer, signed, intact belt is installed", r["status"] == "ok" and r["updated"] == [{"belt_id": "home-front", "version": "2026.12.25"}] and cur() == "2026.12.25", r)
t("the old belt is archived for rollback, not deleted", os.path.isdir(arch) and any(x.startswith("home-front-2026.12.01-") for x in os.listdir(arch)))
t("the installed belt loads (all 14 cartridges hash-checked)", len(H.load_belt(os.path.join(home, "belts", "home-front"))) == 14)
r = go(); t("same version again: nothing to do", r["status"] == "ok" and r["updated"] == [], r)
for v in ("2026.12.26", "2026.12.27", "2026.12.28"):
    publish([entry(v, belt_zip(v), f"z{v}.zip")]); go()
t("only the last 3 archives are kept", len([x for x in os.listdir(arch) if x.startswith("home-front-")]) == 3, os.listdir(arch))

# ---- M3: rollback and freeze protection
hi = SERIAL[0]
publish([entry("2026.12.20", belt_zip("2026.12.20"), "rb.zip")], serial=hi - 1); r = go()
t("an older but validly signed update list is refused (rollback)", r["status"] == "error" and "older than one already seen" in " ".join(r["notices"]) and r["updated"] == [], r)
publish([], expires_days=-1); r = go(); t("an expired update list is refused (freeze)", r["status"] == "error" and "expired" in " ".join(r["notices"]), r)
publish([], expires_days=45); r = go(); t("an update list valid for more than 30 days is refused", r["status"] == "error" and "more than 30 days" in " ".join(r["notices"]), r)
publish([], kid="0" * 16); r = go(); t("an update list naming another key is refused", r["status"] == "error" and "different publisher key" in " ".join(r["notices"]), r)
shutil.rmtree(os.path.join(home, "belts", "home-front"))
publish([entry("2026.12.20", belt_zip("2026.12.20"), "rb2.zip")]); r = go()
t("after the belt is deleted, an older version than one installed before is still refused", r["status"] == "error" and "possible rollback" in " ".join(r["notices"]) and not os.path.exists(os.path.join(home, "belts", "home-front")), r)
publish([entry("2026.12.30", belt_zip("2026.12.30"), "b6.zip")]); r = go(); t("a newer signed list and belt still install", r["updated"] == [{"belt_id": "home-front", "version": "2026.12.30"}], r)
srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
