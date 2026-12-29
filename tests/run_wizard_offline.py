#!/usr/bin/env python3
"""Offline test of the setup wizard, driven through its HTTP API like the page does: token required, hardware,
belts, downloads (local HTTPS, SHA-256 pinned, llama zip unpacked), certificates, the elevated step (recorded),
passphrase, start-with-Windows (recorded), finish, and the launcher picking up the wizard's settings."""
import hashlib, http.server, importlib.util, io, json, os, shutil, ssl, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
import phd_fixtures as F
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])
tmp = tempfile.mkdtemp(prefix="phd-wiz-")
crt, ck = os.path.join(tmp, "c.pem"), os.path.join(tmp, "ck.pem")
subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", ck, "-out", crt, "-days", "2", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"], check=True, capture_output=True)
buf = io.BytesIO(); z = zipfile.ZipFile(buf, "w"); z.writestr("llama-server.exe", "fake exe"); z.writestr("ggml.dll", "fake dll"); z.writestr("../evil.txt", "x"); z.close()
BLOBS = {"/llama-cpu.zip": buf.getvalue(), "/chat.gguf": os.urandom(400000), "/embed.gguf": os.urandom(50000)}
class Srv(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = BLOBS.get(self.path, b""); self.send_response(200 if self.path in BLOBS else 404); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Srv); sc = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); sc.load_cert_chain(crt, ck); srv.socket = sc.wrap_socket(srv.socket, server_side=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"https://127.0.0.1:{srv.server_address[1]}"
ent = lambda path, name: {"name": name, "url": B + path, "size": len(BLOBS[path]), "sha256": hashlib.sha256(BLOBS[path]).hexdigest()}
comp = {"llama_cpp": {"files": {"cpu": ent("/llama-cpu.zip", "llama-cpu.zip"), "cuda": ent("/llama-cpu.zip", "llama-cpu.zip"), "cudart": ent("/llama-cpu.zip", "cudart.zip")}},
        "models": {"chat": ent("/chat.gguf", "gpt-oss-20b-MXFP4.gguf"), "embed": ent("/embed.gguf", "embeddinggemma-300M-Q8_0.gguf")}}
bsrc = os.path.join(tmp, "bundled"); F.make_belt(os.path.join(bsrc, "home-front"), belt_id="home-front")
calls = []
class R:
    def __init__(self, out="", rc=0): self.stdout = out; self.stderr = ""; self.returncode = rc
def run(args, **k):
    calls.append(args)
    if args[0] == "nvidia-smi": return R("NVIDIA GeForce RTX 3060, 12288\n")
    return R()
os.environ["APPDATA"] = os.path.join(tmp, "appdata")
sp = importlib.util.spec_from_file_location("setup_server", os.path.join(ROOT, "windows", "setup_server.py")); WS = importlib.util.module_from_spec(sp); sp.loader.exec_module(WS)
WS.S._ram_mib = lambda: 32768; WS.S.shutil.disk_usage = lambda p: type("U", (), {"free": 200 * 1024 ** 3})()   # this test is about the wizard, not the CI machine
data = os.path.join(tmp, "data")
wz = WS.Wizard(data, components=comp, belts_src=bsrc, run=run, opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=crt))), on_windows=True)
launched = []; wz.launch = lambda: launched.append(True)
hs, url = WS.serve(wz); threading.Thread(target=hs.serve_forever, daemon=True).start(); base = url.split("/?")[0]
def call(path, body=None, token=True):
    h = {"Content-Type": "application/json", **({"X-PHD-Setup": wz.token} if token else {})}
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers=h, method="GET" if body is None else "POST")
    try: r = urllib.request.urlopen(req, timeout=30); return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")

page = urllib.request.urlopen(url, timeout=10)
t("the wizard page loads on 127.0.0.1 with the token in the URL", page.status == 200 and b"Set up PHD Gatlin" in page.read() and "?t=" in url)
s, b = call("/api/state", token=False); t("the API refuses calls without the setup token", s == 403)
s, b = call("/api/hardware", {}); t("operator: nothing runs before the operator statement is ticked", s == 403, b)
s, b = call("/api/state"); t("operator: the box starts unticked and the statement is shown", b.get("operator_accepted") is False and "I am the operator of this installation" in b.get("operator_text", ""), b)
s, b = call("/api/operator", {"accepted": False, "text": WS.OPERATOR_TEXT}); t("operator: an unticked box is refused", s == 400)
s, b = call("/api/operator", {"accepted": True, "text": WS.OPERATOR_TEXT}); rec = json.load(open(os.path.join(data, "operator_acceptance.json")))
t("operator: ticking it is recorded on this computer with date and version", s == 200 and rec["accepted"] and rec["at"] and rec["version"] and rec["text"] == WS.OPERATOR_TEXT, rec)
html = urllib.request.urlopen(url, timeout=10).read().decode()
t("operator: the page checkbox is unticked by default and Start is disabled", 'id="op-ok" type="checkbox">' in html and 'id="op-go" disabled' in html)
s, b = call("/api/finish", {}); t("finishing early names what is missing", s == 400 and "llama_dir" in b["error"] and "elevated" in b["error"], b)
s, b = call("/api/hardware", {}); t("step 2: hardware verdict (12 GB card: graphics card mode)", s == 200 and b["backend"] == "cuda" and b["ok"], b)
s, b = call("/api/belts", {"ids": ["home-front"]}); t("setup has no belts step any more", s == 404, b)
s, b = call("/api/download", {})
for _ in range(100):
    st = call("/api/state")[1]["progress"]
    if st["state"] != "running": break
    time.sleep(0.2)
t("step 4: downloads finish and pass their SHA-256", st["state"] == "done" and all(f["done"] == f["size"] for f in st["files"].values()), st)
t("the model files are in place", os.path.getsize(os.path.join(data, "models", "gpt-oss-20b-MXFP4.gguf")) == len(BLOBS["/chat.gguf"]))
ld = os.path.join(data, "llama")
t("the llama.cpp zip is unpacked flat, and a path escape inside it is skipped", os.path.isfile(os.path.join(ld, "llama-server.exe")) and not os.path.exists(os.path.join(data, "evil.txt")), os.listdir(ld))
s, b = call("/api/certs", {}); t("step 5a: local certificates made, fingerprint shown", s == 200 and len(b["root_sha256"]) == 64, b)
s, b = call("/api/elevate", {}); ps = [c for c in calls if c[0] == "powershell"]
t("step 5b: ONE elevated call (Start-Process -Verb RunAs ... admin-apply)", s == 200 and b["ok"] and len(ps) == 1 and "-Verb RunAs" in ps[0][-1] and "admin-apply" in ps[0][-1], (b, ps))
s, b = call("/api/passphrase", {"p": "short"}); t("step 6: a short passphrase is refused", s == 400)
s, b = call("/api/passphrase", {"p": "a long enough passphrase"}); t("step 6: passphrase saved as a hash, never in plain text", s == 200 and "a long enough passphrase" not in open(os.path.join(data, "pass.json")).read())
s, b = call("/api/startup", {"on": True}); ps = [c for c in calls if c[0] == "powershell"]
t("step 7: start-with-Windows makes a Startup-folder shortcut (no admin)", s == 200 and len(ps) == 2 and "Startup" in ps[1][-1] and "RunAs" not in ps[1][-1], ps[-1])
s, b = call("/api/finish", {}); cfg = json.load(open(os.path.join(data, "settings.json")))
t("step 8: finish marks setup complete and starts PHD Gatlin", s == 200 and cfg["setup_complete"] and launched == [True], cfg)
lp = importlib.util.spec_from_file_location("phd_launch", os.path.join(ROOT, "windows", "phd_launch.py")); os.environ.pop("PHD_LLAMA_DIR", None); os.environ["PHD_HOME"] = data
LM = importlib.util.module_from_spec(lp); lp.loader.exec_module(LM)
t("the launcher uses the wizard's llama folder and graphics-card mode", LM.model_cmds(LM.settings())["chat"][1][0] == os.path.join(ld, "llama-server" + LM.EXE) and "99" in LM.model_cmds(LM.settings())["chat"][1])
hs.shutdown(); srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
