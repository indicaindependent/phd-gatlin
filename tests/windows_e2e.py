#!/usr/bin/env python3
"""End-to-end run of the INSTALLED PHD Gatlin on a real Windows machine (GitHub's windows runner; Windows Server, not
Windows 11). Run with the installed embedded Python: "C:\\Program Files\\PHD Gatlin\\python\\python.exe" tests\\windows_e2e.py
Real: the MSI's files, hardware check, downloads, the pinned llama.cpp CPU build, certutil, the hosts
file, the elevated step, the Startup shortcut, the launcher, HTTPS trusted through the Windows store, the remove item.
Stand-in: the 12 GB chat model (a small stub answers its port). No belts: none ship, so no embedder is downloaded or started."""
import hashlib, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.request
from http.server import ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import phd_fixtures as F
INST = os.path.join(os.environ["ProgramFiles"], "PHD Gatlin"); APP = os.path.join(INST, "app")
DATA = os.path.join(os.environ["LOCALAPPDATA"], "PHD Gatlin"); HOSTS = os.path.join(os.environ["SystemRoot"], "System32", "drivers", "etc", "hosts")
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name, flush=True)
    else: bad += 1; print("FAIL", name, "|", str(info)[:600], flush=True)
def load(name, path):
    sp = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
def ps(cmd): return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd], capture_output=True, text=True)

t("running on the installed embedded Python", sys.executable.lower().startswith(INST.lower()), sys.executable)
import cryptography
t("the bundled cryptography library loads on Windows", cryptography.__version__.startswith("50."), cryptography.__version__)
menu = os.path.join(os.environ["ProgramData"], "Microsoft", "Windows", "Start Menu", "Programs", "PHD Gatlin")
links = sorted(os.listdir(menu)) if os.path.isdir(menu) else []
t("the three Start menu items are installed (open, save log for support, remove address and certificate)", len(links) == 3, links)

class Chat(F.Stub):
    def do_GET(self):
        b = b'{"status":"ok","data":[{"id":"gpt-oss-20b-MXFP4.gguf"}]}'; self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
chat = ThreadingHTTPServer(("127.0.0.1", 8091), Chat); threading.Thread(target=chat.serve_forever, daemon=True).start()

WS = load("setup_server", os.path.join(APP, "windows", "setup_server.py"))
comp = json.load(open(os.path.join(APP, "windows", "components.json")))
blob = b"stand-in for the 12 GB chat model"   # placed in advance; setup skips a file whose SHA-256 already matches
os.makedirs(os.path.join(DATA, "models"), exist_ok=True); open(os.path.join(DATA, "models", "gpt-oss-20b-MXFP4.gguf"), "wb").write(blob)
comp["models"]["chat"] = {"name": "gpt-oss-20b-MXFP4.gguf", "url": "https://example.invalid/unused", "size": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
wz = WS.Wizard(DATA, components=comp)
try: wz.hardware(); t("nothing in setup runs before the operator statement is ticked", False)
except Exception: pass
try: wz.operator(False, WS.OPERATOR_TEXT); t("an unticked operator box is refused", False)
except ValueError: t("an unticked operator box is refused", True)
wz.operator(True, WS.OPERATOR_TEXT); t("the operator statement is recorded with date and version", json.load(open(os.path.join(DATA, "operator_acceptance.json")))["version"])
h = wz.hardware(); t("hardware check reads this Windows machine (no NVIDIA here: processor mode)", h["backend"] == "cpu" and h["ram_mib"] > 4000 and h["free_mib"] > 0, h)
wz.start_downloads()
t0 = time.time()
while wz.progress["state"] == "running" and time.time() - t0 < 900: time.sleep(5)
t("the real llama.cpp CPU build downloads and passes SHA-256, with no embedder", wz.progress["state"] == "done", wz.progress)
exe = os.path.join(DATA, "llama", "llama-server.exe")
r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=120) if os.path.exists(exe) else None
t("llama-server.exe runs (its DLLs load)", r is not None and r.returncode == 0, r and (r.returncode, r.stderr[-300:]))

wz.certs(); open(os.path.join(DATA, "certs", "root.crt"), "wb").write(b"not a certificate"); e = wz.elevate()
t("a failed admin step reports its own reason through the real PowerShell", not e.get("ok") and "certificate made in this step" in e.get("error", ""), e)
def acl(): return subprocess.run(["icacls", HOSTS], capture_output=True, text=True).stdout
def etc(): return sorted(f for f in os.listdir(os.path.dirname(HOSTS)) if "phd-new" in f)
acl0 = acl(); t("the bundled Python is 3.14", sys.version_info[:2] == (3, 14) and "PHD Gatlin" in sys.executable, sys.version)
# what a program running as the user could plant before setup: links (junctions need no admin rights) to a folder it can't write
trap = os.path.join(os.environ["ProgramFiles"], "phd-trap"); uff = os.path.join(os.environ["LOCALAPPDATA"], "Mozilla Firefox"); oldpd = os.path.join(os.environ["ProgramData"], "PHD Gatlin")
os.makedirs(trap); os.makedirs(uff, exist_ok=True); planted = [subprocess.run(["cmd", "/c", "mklink", "/J", p, trap], capture_output=True, text=True).returncode for p in (os.path.join(uff, "distribution"), oldpd)]
hk = r"HKCU\SOFTWARE\Mozilla\Mozilla Firefox\0.0 (test)\Main"; subprocess.run(["reg", "add", hk, "/v", "Install Directory", "/d", uff, "/f"], capture_output=True)
c = wz.certs(); e = wz.elevate(); t("the one admin step succeeds (certutil + hosts)", e.get("ok"), e)
t("planted links are not followed by the admin step", planted == [0, 0] and os.listdir(trap) == [], (planted, os.listdir(trap)))
t("no certificate copy is left in ProgramData", not [x for x in os.listdir(os.environ["ProgramData"]) if x.startswith("PHD Gatlin-")])
pol = subprocess.run(["reg", "query", r"HKLM\SOFTWARE\Policies\Mozilla\Firefox\Certificates", "/v", "ImportEnterpriseRoots"], capture_output=True, text=True)
t("the Firefox policy for the whole PC is set", pol.returncode == 0 and "0x1" in pol.stdout, pol.stdout + pol.stderr)
KF = load("phd_setup_kf", os.path.join(APP, "windows", "phd_setup.py")); kf = {n: KF.known_folder(n) for n in KF.KNOWN if n != "System"}
t("Windows names its own folders", all(os.path.normcase(v) == os.path.normcase(os.environ[n]) for n, v in kf.items()), kf)
# a changed SystemRoot, and a planted certutil.exe in the current folder and first on PATH
import shutil, tempfile
real32 = os.path.dirname(os.path.dirname(os.path.dirname(HOSTS))); pl = tempfile.mkdtemp(); shutil.copy(os.path.join(real32, "whoami.exe"), os.path.join(pl, "certutil.exe"))
was = (os.getcwd(), os.environ["SystemRoot"], os.environ["PATH"]); os.chdir(pl); os.environ["PATH"] = pl + ";" + was[2]
try:
    out = KF.system_run(["certutil", "-store", "Root", KF.ROOT_CN], capture_output=True, text=True).stdout or ""; os.environ["SystemRoot"] = pl; hp = KF.hosts_path()
finally: os.chdir(was[0]); os.environ["SystemRoot"] = was[1]; os.environ["PATH"] = was[2]
t("a planted certutil.exe is not used", KF.ROOT_CN in out, out)
t("a changed SystemRoot doesn't move the hosts file", os.path.normcase(hp) == os.path.normcase(HOSTS), hp)
shutil.rmtree(pl, ignore_errors=True)
for p in (os.path.join(uff, "distribution"), oldpd): os.rmdir(p)   # removes the link only
subprocess.run(["reg", "delete", hk.rsplit("\\", 1)[0], "/f"], capture_output=True); os.rmdir(trap)
thumb = wz_thumb = load("phd_setup", os.path.join(APP, "windows", "phd_setup.py")).root_thumbprint(os.path.join(DATA, "certs"))
st = subprocess.run(["certutil", "-store", "Root", thumb], capture_output=True, text=True)
t("the local root is in the Windows trust store", st.returncode == 0 and "PHD Gatlin" in st.stdout, st.stdout[-300:])
acl1 = acl(); t("the hosts file keeps its Windows permissions, inherited as before", bool(acl0) and acl1 == acl0, [x.strip() for x in acl1.splitlines() if x not in acl0.splitlines()])
t("no temporary copy is left beside the hosts file", not etc(), etc())
SW = load("phd_setup_acl", os.path.join(APP, "windows", "phd_setup.py")); own = os.path.join(DATA, "acl-test.txt"); open(own, "wb").write(b"one")
g = subprocess.run(["icacls", own, "/inheritance:r", "/grant:r", "*S-1-5-32-544:(F)", "*S-1-5-32-546:(R)"], capture_output=True, text=True); own0 = SW._access(own)
SW.safe_write(own, b"two"); own1 = SW._access(own)
t("a file with its own permissions keeps exactly those", g.returncode == 0 and bool(own0) and SW._same_access(own0, own1) and open(own, "rb").read() == b"two", (g.stdout, g.stderr, own0, own1)); os.remove(own)
t("the hosts file has phd.home.arpa", "127.0.0.1 phd.home.arpa" in open(HOSTS).read())
wz.passphrase("a long enough passphrase"); s = wz.startup(True)
lnk = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "PHD Gatlin.lnk")
t("the start-with-Windows shortcut is created", s.get("ok") and os.path.exists(lnk), s)
wz.finish()   # starts the real launcher with pythonw, as on a user's PC
page = None; t0 = time.time()
while time.time() - t0 < 600:
    page = ps("try { (Invoke-WebRequest -UseBasicParsing -Uri https://phd.home.arpa/ -TimeoutSec 10).StatusCode } catch { $_.Exception.Message }")
    if page.stdout.strip() == "200": break
    time.sleep(5)
log = lambda n: open(os.path.join(DATA, n), errors="replace").read()[-500:] if os.path.exists(os.path.join(DATA, n)) else ""
t("https://phd.home.arpa opens, trusted by Windows itself (no warnings)", page.stdout.strip() == "200", (page.stdout, log("launcher.log")))
try: emb = urllib.request.urlopen("http://127.0.0.1:8092/health", timeout=10).status
except Exception as x: emb = str(x)
t("with no belts, no embedding server is started", emb != 200, emb)
p2 = subprocess.run([sys.executable, os.path.join(APP, "windows", "phd_launch.py")], capture_output=True, text=True, timeout=120)
t("opening PHD Gatlin a second time just opens the page", "already running" in p2.stdout, p2.stdout + p2.stderr)

# the Start menu remove item, run exactly as installed (the runner is already elevated, so there is no prompt)
rm = os.path.join(menu, "PHD Gatlin - remove address and certificate.lnk")
q = ps(f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{rm}'); $p=Start-Process -FilePath $s.TargetPath -ArgumentList $s.Arguments -Wait -PassThru; $p.ExitCode")
time.sleep(20)
st = subprocess.run(["certutil", "-store", "Root", thumb], capture_output=True, text=True)
t("the remove item deletes the certificate and the hosts line", st.returncode != 0 and "phd.home.arpa" not in open(HOSTS).read(), (q.stdout, q.stderr, st.returncode))
ps("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'phd_launch|llama-server' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
chat.shutdown()
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
