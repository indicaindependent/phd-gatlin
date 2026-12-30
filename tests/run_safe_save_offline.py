#!/usr/bin/env python3
"""Saving the hosts file and settings: whatever fails, and whenever it stops, the old file or the new one is there, never half."""
import importlib.util, json, os, shutil, signal, stat, subprocess, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])
def load(name, *p):
    sp = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *p)); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
S = load("phd_setup", "windows", "phd_setup.py"); tmp = tempfile.mkdtemp(prefix="phd-safe-"); os.environ["PHD_HOME"] = os.path.join(tmp, "data")
f = os.path.join(tmp, "f"); rd = lambda p=f: open(p, "rb").read(); left = lambda: [x for x in os.listdir(tmp) if "phd-new" in x]
def no(*a): raise PermissionError("in use")
open(f, "wb").write(b"old"); os.chmod(f, 0o640); S.safe_write(f, b"new")
t("a file is replaced, keeps its permissions, and leaves no copy behind", rd() == b"new" and stat.S_IMODE(os.stat(f).st_mode) == 0o640 and not left(), (rd(), left()))
I = "(A;ID;FA;;;SY)(A;ID;FA;;;BA)(A;ID;0x1200a9;;;BU)"; X = I.replace(";ID;", ";;")
t("Windows permissions: the same inherited list matches, whatever the bookkeeping flags", S._same_access("D:AI" + I, "D:" + I) and S._same_access("D:ARAI" + I, "D:AI" + I))
t("Windows permissions: explicit, protected, extra or unreadable lists don't match", not any(S._same_access(a, "D:AI" + I) for a in ("D:" + X, "D:PAI" + I, "D:AI(A;;FR;;;BG)" + I, None, "")) and not S._same_access(None, None))
n = []; S.safe_write(f, b"new", swap=lambda *a: n.append(1)); t("the same content is not written again", not n)
def twice(a, b):
    n.append(1)
    if len(n) < 3: raise PermissionError("in use")
    os.replace(a, b)
S.safe_write(f, b"v2", swap=twice, wait=0); t("a file in use for a moment is tried again", rd() == b"v2" and len(n) == 3)
ino = os.stat(f).st_ino; S.safe_write(f, b"v3", swap=no, wait=0); t("if the swap is never allowed, it is saved in place", rd() == b"v3" and os.stat(f).st_ino == ino and not left())
# the in-place save fails half way: the old bytes come back, and the error is reported
real = open; state = {"n": 0}
class Half:
    def __init__(self, h): self.h = h
    def __enter__(self): return self
    def __exit__(self, *a): self.h.close()
    def write(self, d): self.h.write(d[:2]); self.h.flush(); raise OSError("disk full")
def bad_open(p, mode="r", *a, **k):
    h = real(p, mode, *a, **k)
    if p == f and mode == "wb":
        state["n"] += 1
        if state["n"] == 1: return Half(h)
    return h
S.open = bad_open
try: S.safe_write(f, b"longer content", swap=no, wait=0); err = None
except OSError as e: err = e
finally: del S.open
t("a save that fails half way puts the old file back and says so", rd() == b"v3" and err is not None and not left(), (rd(), err))
# killed at a random moment, many times: always one whole version
A, B = b"A" * 300000, b"B" * 300000; whole = set(); g = os.path.join(tmp, "g"); real(g, "wb").write(A)
code = f"import importlib.util as i;s=i.spec_from_file_location('p',{os.path.join(ROOT, 'windows', 'phd_setup.py')!r});m=i.module_from_spec(s);s.loader.exec_module(m);print('go',flush=True)\nwhile 1:\n m.safe_write({g!r},b'A'*300000);m.safe_write({g!r},b'B'*300000)"
for k in range(12):
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE); p.stdout.readline(); time.sleep(0.01 + k * 0.004); p.kill(); p.wait(); p.stdout.close(); d = rd(g); whole.add(d in (A, B))
t("killed 12 times while saving: never half a file", whole == {True})
# hosts
h = os.path.join(tmp, "hosts"); base = "# B\u00fcro\r\n10.0.0.5 drucker\r\n".encode("cp1252"); real(h, "wb").write(base); S.hosts_add(h)
t("hosts: our line is added, the rest is untouched, the backup is exact", rd(h).startswith(base) and b"127.0.0.1 phd.home.arpa" in rd(h) and rd(h + ".phd-backup") == base)
once = rd(h); m0 = os.stat(h).st_mtime_ns; S.hosts_add(h); t("hosts: adding it again changes nothing on disk", rd(h) == once and os.stat(h).st_mtime_ns == m0)
S.hosts_remove(h); t("hosts: removing it gives the original bytes back", rd(h) == base)
odd = b"10.0.0.5 drucker\n\n\n"; real(h, "wb").write(odd); S.hosts_remove(h); t("hosts: a file without our line is left exactly as it is", rd(h) == odd)
reads = []; rh = S._read_hosts
def racing(p):
    reads.append(1)
    if len(reads) == 2: real(p, "ab").write(b"10.0.0.7 other-program\n")
    return rh(p)
S._read_hosts = racing; S.hosts_add(h); S._read_hosts = rh
t("hosts: a line another program adds at the same moment is kept", b"other-program" in rd(h) and rd(h).count(b"phd.home.arpa\n") == 1, rd(h))
def always(p): real(p, "ab").write(b"#x\n"); return rh(p)
S._read_hosts = always
try: S.hosts_remove(h); err = None
except OSError as e: err = e
S._read_hosts = rh; t("hosts: if it never stops changing, setup gives up instead of overwriting", err is not None and b"other-program" in rd(h))
# Firefox
class R: returncode = 0; stdout = ""; stderr = ""
def ff(content):
    d = tempfile.mkdtemp(dir=tmp); os.makedirs(os.path.join(d, "distribution")); p = os.path.join(d, "distribution", "policies.json")
    if content is not None: real(p, "wb").write(content)
    S.firefox_trust(run=lambda *a, **k: R(), ff_dirs=[d]); return p, d
p, d = ff(b'\xef\xbb\xbf{"policies": {"DisableTelemetry": true}}'); j = json.loads(rd(p)); t("Firefox: a policy file saved with a byte-order mark keeps its settings", j["policies"]["DisableTelemetry"] is True and j["policies"]["Certificates"]["ImportEnterpriseRoots"] is True, j)
for c in (b"{ not json", b"[]", b'{"policies": {"Certificates": []}}'):
    p, d = ff(c); t("Firefox: a policy file we can't use is left alone and setup goes on: " + c.decode(), rd(p) == c and os.listdir(os.path.dirname(p)) == ["policies.json"], rd(p))
p, d = ff(None); S.firefox_untrust(run=lambda *a, **k: R(), ff_dirs=[d]); t("Firefox: a policy file we made is removed again", not os.path.exists(p))
# settings
WS = load("setup_server", "windows", "setup_server.py"); wz = WS.Wizard(os.environ["PHD_HOME"], components={"models": {}}, run=lambda *a, **k: R(), on_windows=False)
T = [threading.Thread(target=lambda i=i: [wz.save(**{f"k{i}_{q}": q}) for q in range(25)]) for i in range(6)]; [x.start() for x in T]; [x.join() for x in T]
t("settings saved from six threads at once: nothing is lost", len([k for k in wz.settings() if k.startswith("k")]) == 150, len(wz.settings()))
LM = load("phd_launch", "windows", "phd_launch.py"); t("the launcher reads and saves the same file", LM.settings() == wz.settings()); LM._save_json(os.path.join(LM.DATA, "settings.json"), {"x": 1}); t("and setup sees it", wz.settings() == {"x": 1})
t("no settings yet reads as empty", S.load_json(os.path.join(tmp, "none.json")) == {})
src = "".join(real(os.path.join(ROOT, "windows", x), encoding="utf-8").read() for x in ("phd_setup.py", "phd_launch.py", "setup_server.py"))
t("nothing saves settings.json the old way", 'settings.json"), "w"' not in src)
shutil.rmtree(tmp, ignore_errors=True); print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
