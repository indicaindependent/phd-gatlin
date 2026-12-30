#!/usr/bin/env python3
"""Setup must say why the admin step failed, carry on where it stopped, and never fail without telling the person."""
import http.server, importlib.util, json, os, shutil, sys, tempfile, threading, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])
def load(name, *p):
    sp = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *p)); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
tmp = tempfile.mkdtemp(prefix="phd-rec-"); os.environ["PHD_HOME"] = data = os.path.join(tmp, "data")
WS = load("setup_server", "windows", "setup_server.py"); LM = load("phd_launch", "windows", "phd_launch.py"); LG = load("phd_log", "harness", "phd_log.py")
WS.S._ram_mib = lambda: 32768; WS.S.shutil.disk_usage = lambda p: type("U", (), {"free": 200 * 1024 ** 3})()
rc = [0]; ps = []
class R:
    def __init__(self, code, out=""): self.returncode = code; self.stdout = out; self.stderr = ""
def run(a, **k):
    if a[0] == "powershell": ps.append(a[-1]); return R(rc[0], "text from Windows")
    return R(1)
wz = WS.Wizard(data, components={"llama_cpp": {"files": {"cpu": {"name": "l.zip", "size": 1}}}, "models": {"chat": {"name": "m.gguf", "size": 5}}}, run=run, on_windows=True)
# ---- resume
t("a new PC opens at step 1", wz.next_step() == 1)
wz.operator(True, WS.OPERATOR_TEXT); t("then This PC", wz.next_step() == 2)
wz.save(backend="cpu", hardware_ok=False); t("a PC that failed the check stays on This PC", wz.next_step() == 2)
wz.save(hardware_ok=True); t("then Downloads", wz.next_step() == 3)
os.makedirs(os.path.join(data, "llama")); os.makedirs(os.path.join(data, "models")); wz.save(llama_dir=os.path.join(data, "llama")); m = os.path.join(data, "models", "m.gguf")
open(m, "wb").write(b"123"); t("a half-finished model goes back to Downloads", wz.next_step() == 3)
open(m, "wb").write(b"12345"); t("finished downloads open at Address", wz.next_step() == 4)
# ---- the admin step says what happened
def why(code): rc[0] = code; return wz.elevate()
e = why(-1073741801); t("a Windows start failure shows its code and how to check Windows itself", not e["ok"] and "0xc0000017" in e["error"] and "Run as administrator" in e["error"], e)
t("the unsigned form of the same code reads the same", why(3221225495)["error"] == e["error"])
t("a closed permission window says choose Yes", "choose Yes" in why(1223)["error"])
t("a blocked hosts file is named, without telling anyone to turn security off", "hosts file" in why(23)["error"] and "don't turn it off" in why(23)["error"])
t("an unknown code is shown", "code 7" in why(7)["error"])
t("a failed admin step is not marked done", wz.next_step() == 4 and not wz.settings().get("elevated"))
log = open(os.path.join(data, "logs", "setup.log")).read(); t("the reason is in the support log", "admin_step.failed" in log and "0xc0000017" in log, log[-300:])
t("the PowerShell command has balanced braces and still asks once", ps[-1].count("{") == ps[-1].count("}") and ps[-1].count("RunAs") == 1 and "{{" not in ps[-1], ps[-1])
t("the admin step passes when Windows says 0", why(0)["ok"]); wz.certs(); t("then Passphrase", wz.next_step() == 5)
wz.save(passphrase_set=True); t("then Start with Windows", wz.next_step() == 6); wz.save(start_with_windows=False); t("then Ready", wz.next_step() == 7)
t("start with Windows is offered on 32 GB", wz.state()["startup_advised"] is True); WS.S._ram_mib = lambda: 16000; t("and not on 16 GB", wz.state()["startup_advised"] is False)
# ---- each stage has its own code
S = WS.S; cd = os.path.join(tmp, "c"); S.make_ca(cd); hosts = os.path.join(tmp, "hosts"); open(hosts, "w").write("127.0.0.1 localhost\n")
def stage(cert=cd, run=lambda *a, **k: R(0), hosts=hosts, td=os.path.join(tmp, "td")):
    try: S.admin_apply(cert, run=run, hosts=hosts, ff_dirs=[], trust_dir=td); return 0
    except Exception as x: return getattr(x, "phd_stage", None)
t("stage 20: certificate missing", stage(cert=os.path.join(tmp, "none")) == 20)
t("stage 21: folder not locked", stage(run=lambda a, **k: R(1 if a[0] == "icacls" else 0)) == 21)
t("stage 22: certificate refused", stage(run=lambda a, **k: R(1 if a[0] == "certutil" else 0)) == 22)
t("stage 23: hosts file blocked", stage(hosts=os.path.join(tmp, "no", "such", "hosts")) == 23)
t("every stage has a message", all(c in S.ADMIN_ERRORS for c in (20, 21, 22, 23, 24)))
# ---- the launcher
os.remove(os.path.join(data, "settings.json")); shown = []; LM.show_message = lambda m: shown.append(m); opened = []
th = threading.Thread(target=LM.first_run, kwargs={"opener": lambda u: opened.append(u) or True}, daemon=True); th.start()
for _ in range(50):
    if opened: break
    time.sleep(0.1)
t("the first start opens setup", len(opened) == 1 and "?t=" in opened[0], opened)
LM.lock_owner_is_ours = lambda pid: True
LM.first_run(opener=lambda u: opened.append(u) or True); t("a second start reuses the running setup", len(opened) == 2 and opened[0] == opened[1], opened)
z = LG.support_zip(data); t("the setup address is never in the support log", opened[0].split("t=")[1].encode() not in z and b"setup.json" not in z)
LM.open_setup("http://127.0.0.1:1/?t=x", lambda u: False); t("no browser: the address is shown", "http://127.0.0.1:1/?t=x" in shown[-1])
LM.open_setup("http://127.0.0.1:1/", lambda u: 1 / 0); t("a browser error is shown too", len(shown) == 2)
def boom(): raise ValueError("unreadable")
g = LM.GraphicsGuard(); g.__enter__(); LM.settings = boom
try: g.__exit__(None, None, None); lost = False
except ValueError: lost = True
t("an unreadable settings file never loses a finished answer", not lost)
shutil.rmtree(tmp, ignore_errors=True); print(f"{ok}/{ok + bad} passed"); sys.stdout.flush(); os._exit(1 if bad else 0)
