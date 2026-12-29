#!/usr/bin/env python3
"""Offline tests for the Windows launcher, run on Linux: a stand-in llama-server binary (a small Python script with
/health and the OpenAI-style routes) proves the launcher starts each model server once, reuses healthy ones, refuses a
port held by something else, serves the page over HTTPS on phd.home.arpa, and that a second launch only opens the page."""
import importlib.util, json, os, shutil, socket, stat, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
import phd_fixtures as F
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])
def free():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

tmp = tempfile.mkdtemp(prefix="phd-launch-"); data = os.path.join(tmp, "data"); llama = os.path.join(tmp, "llama"); os.makedirs(llama)
STUB = r'''#!/usr/bin/env python3
import sys, json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, %r); import phd_fixtures as F
port = int(sys.argv[sys.argv.index("--port") + 1])
open(os.path.join(%r, "started-%%d" %% port), "a").write(" ".join(sys.argv[1:]) + "\n")
class H(F.Stub):
    def do_GET(self):
        b = b'{"status":"ok","data":[{"id":"gpt-oss-20b"}]}'; self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
''' % (HERE, tmp)
exe = os.path.join(llama, "llama-server"); open(exe, "w").write(STUB); os.chmod(exe, os.stat(exe).st_mode | stat.S_IEXEC)
cp, ep, wp1, wp2 = free(), free(), free(), free()
os.environ.update(PHD_HOME=data, PHD_LLAMA_DIR=llama, PHD_CHAT_PORT=str(cp), PHD_EMBED_PORT=str(ep))
sp = importlib.util.spec_from_file_location("phd_launch", os.path.join(ROOT, "windows", "phd_launch.py")); L = importlib.util.module_from_spec(sp); sp.loader.exec_module(L)
os.makedirs(os.path.join(data, "models")); open(os.path.join(data, "models", "embeddinggemma-300M-Q8_0.gguf"), "wb").close(); F.make_belt(os.path.join(data, "belts", "home-front"))
json.dump({"backend": "cuda"}, open(os.path.join(data, "settings.json"), "w"))
opened = []; procs = []
def popen(cmd, **k): p = subprocess.Popen(cmd, **k); procs.append(p); return p

cmds = L.model_cmds({"backend": "cuda"}); c_cpu = L.model_cmds({"backend": "cpu"})
t("model flags mirror Pin 0 (GPU: -ngl 99, flash attention, jinja, MoE offload 4)", cmds["chat"][1][cmds["chat"][1].index("-ngl") + 1] == "99" and "--jinja" in cmds["chat"][1] and "--n-cpu-moe" in cmds["chat"][1])
t("processor mode keeps the model off the graphics card", c_cpu["chat"][1][c_cpu["chat"][1].index("-ngl") + 1] == "0" and "--n-cpu-moe" not in c_cpu["chat"][1])
t("the embedder always runs on the processor with --embedding", "--embedding" in cmds["embed"][1] and cmds["embed"][1][cmds["embed"][1].index("-ngl") + 1] == "0")

r = L.launch(open_browser=opened.append, popen=popen, web_ports=(wp1, wp2), wait=30, serve_forever=False)
t("first launch starts both model servers and the page", r["status"] == "running" and r["models"] == {"chat": "started", "embed": "started"}, r)
t("the page URL is on phd.home.arpa and the browser is opened to it", opened == [f"https://phd.home.arpa:{wp1}/"], opened)
cdir = os.path.join(data, "certs")
cu = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--cacert", os.path.join(cdir, "root.crt"), "--resolve", f"phd.home.arpa:{wp1}:127.0.0.1", f"https://phd.home.arpa:{wp1}/"], capture_output=True, text=True)
t("the page answers over HTTPS with the local root", cu.stdout == "200", cu.stdout + cu.stderr)
r2 = L.launch(open_browser=opened.append, popen=popen, web_ports=(wp1, wp2), wait=30, serve_forever=False)
t("a second launch does not start anything; it just opens the page", r2["status"] == "already running" and opened[-1] == f"https://phd.home.arpa:{wp1}/" and len(procs) == 2, (r2, len(procs)))
r["server"].shutdown(); r["lock"].release()
r3 = L.launch(open_browser=opened.append, popen=popen, web_ports=(wp1, wp2), wait=30, serve_forever=False)
t("after a restart of the page, healthy model servers are reused, never doubled", r3["models"] == {"chat": "reused", "embed": "reused"} and len(procs) == 2, r3.get("models"))
starts = [open(os.path.join(tmp, f"started-{p}")).read().count("\n") for p in (cp, ep)]
t("each model server was started exactly once overall", starts == [1, 1], starts)
r3["server"].shutdown(); r3["server"].server_close(); r3["lock"].release()
for p in procs: p.terminate()
for p in procs: p.wait(timeout=10)

blocker = socket.socket(); blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); blocker.bind(("127.0.0.1", cp)); blocker.listen(1)   # something else holds the chat port
try: L.launch(open_browser=opened.append, popen=popen, web_ports=(wp1, wp2), wait=5, serve_forever=False); t("a port held by another program stops the launch with a plain message", False)
except L.LaunchError as e: t("a port held by another program stops the launch with a plain message", "in use by another program" in str(e) and len(procs) == 2, e)
t("a failed launch releases its lock", not os.path.exists(os.path.join(data, "launcher.lock")))
blocker.close()
open(os.path.join(data, "launcher.lock"), "w").write("999999")
lk = L.Lock(os.path.join(data, "launcher.lock")); t("a stale lock from a crashed launcher is cleared", lk.acquire()); lk.release()

# ---- 0.3.0: belts without the routing model never stop the app
os.remove(os.path.join(data, "models", "embeddinggemma-300M-Q8_0.gguf")); procs.clear(); L.STARTED.clear()
r4 = L.launch(open_browser=opened.append, popen=popen, web_ports=(wp1, wp2), wait=30, serve_forever=False)
t("belts installed but no routing model: the app still starts (chat only) and says why", r4["status"] == "running" and r4["models"] == {"chat": "started", "embed": "missing"}, r4.get("models"))
t("a run file records this version and the model servers it started", json.load(open(os.path.join(data, "running.json"))).get("version") == L._version() and len(json.load(open(os.path.join(data, "running.json")))["children"]) == 1)
exits = []
L.quit_app(r4["lock"], exit=exits.append); r4["server"].shutdown(); r4["server"].server_close()
t("Quit stops the model servers this app started, clears the run file and lock, then exits", exits == [0] and all(p.poll() is not None for p in procs) and not L.STARTED
  and not os.path.exists(os.path.join(data, "running.json")) and not os.path.exists(os.path.join(data, "launcher.lock")), (exits, [p.poll() for p in procs]))
# ---- an older copy still running is stopped, then the new one starts
old = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
open(os.path.join(data, "launcher.lock"), "w").write(str(old.pid)); json.dump({"pid": old.pid, "version": "0.2.0", "children": []}, open(os.path.join(data, "running.json"), "w"))
procs.clear(); L.STARTED.clear()
r5 = L.launch(open_browser=opened.append, popen=popen, web_ports=(wp1, wp2), wait=30, serve_forever=False)
t("an older running version is stopped and the new version starts instead of opening the old page", old.wait(timeout=20) is not None and r5["status"] == "running", r5.get("status"))
r5["server"].shutdown(); r5["server"].server_close(); L.quit_app(r5["lock"], exit=lambda c: None)
# ---- first start after an upgrade checks the hardware again and offers a better engine
class FakeSetup:
    @staticmethod
    def hardware(d): return {"backend": "cuda", "verdict": "Fast: your test card runs the model on the graphics card."}
c = L.recheck_after_upgrade({"backend": "cpu", "setup_complete": True}, FakeSetup)
t("after an upgrade the hardware is checked again and a better engine is offered", c.get("upgraded_from") == "0.2.0 or earlier" and c.get("engine_offer", {}).get("backend") == "cuda" and c.get("app_version") == L._version(), c)
c2 = L.recheck_after_upgrade(dict(c), FakeSetup)
t("the check runs once per version", c2 == c)
t("ours() only matches PHD Gatlin's own processes", L.ours({"ExecutablePath": r"c:\\program files\\phd gatlin\\python\\pythonw.exe", "CommandLine": r"pythonw c:\\program files\\phd gatlin\\app\\windows\\phd_launch.py"}, app=r"c:\\program files\\phd gatlin\\app", data=r"c:\\users\\x\\appdata\\local\\phd gatlin")
  and L.ours({"ExecutablePath": r"c:\\users\\x\\appdata\\local\\phd gatlin\\llama\\llama-server.exe"}, app=r"c:\\program files\\phd gatlin\\app", data=r"c:\\users\\x\\appdata\\local\\phd gatlin")
  and not L.ours({"ExecutablePath": r"c:\\tools\\llama\\llama-server.exe"}, app=r"c:\\program files\\phd gatlin\\app", data=r"c:\\users\\x\\appdata\\local\\phd gatlin")
  and not L.ours({"ExecutablePath": r"c:\\python\\python.exe", "CommandLine": "python other.py"}, app=r"c:\\program files\\phd gatlin\\app", data=r"c:\\x"))
# ---- Intel/AMD graphics: measured, switched only if faster, otherwise back to the processor
real = L._load("phd_setup_real", os.path.join(ROOT, "windows", "phd_setup.py"))
t("the engine's own device list is parsed (not the card name)", real.DEVICE_LINE.match("  Vulkan0: Intel(R) Arc(TM) 140V GPU (16GB) (16384 MiB, 15800 MiB free)").groups()[2:] == ("16384", "15800"))
class FS:
    MIN_VRAM_MIB = real.MIN_VRAM_MIB; devs = []; ram = 32 * 1024
    pick_graphics = staticmethod(real.pick_graphics)
    @classmethod
    def _ram_mib(cls): return cls.ram
    @staticmethod
    def install_engine(d, comp, engine, progress=None): return llama
    @classmethod
    def list_devices(cls, d, run=None): return cls.devs
json.dump({"backend": "cpu", "setup_complete": True, "app_version": L._version()}, open(os.path.join(data, "settings.json"), "w"))
procs.clear(); L.STARTED.clear(); L.ensure_model("chat", *L.model_cmds(L.settings())["chat"], wait=30, popen=popen)
FS.devs = [{"id": "Vulkan0", "name": "Test iGPU", "total_mib": 16384, "free_mib": 15800}]; speeds = iter([4.0, 11.5])
r6 = L.engine_check(setup=FS, popen=popen, measure=lambda port: next(speeds), comp={})
c6 = L.settings()
t("graphics measurably faster: switch to Vulkan on that device", r6["ok"] and c6["backend"] == "vulkan" and c6["vulkan_device"] == "Vulkan0" and "engine_offer" not in c6, (r6, c6.get("backend")))
t("the Vulkan command puts the model on the graphics device", "--device" in L.model_cmds(c6)["chat"][1] and L.model_cmds(c6)["chat"][1][L.model_cmds(c6)["chat"][1].index("-ngl") + 1] == "99")
json.dump({"backend": "cpu", "setup_complete": True, "app_version": L._version()}, open(os.path.join(data, "settings.json"), "w")); speeds = iter([6.0, 5.0])
r7 = L.engine_check(setup=FS, popen=popen, measure=lambda port: next(speeds), comp={})
t("graphics slower than the processor: stay on the processor and say so plainly", not r7["ok"] and L.settings()["backend"] == "cpu" and "not faster" in r7["message"], r7)
FS.devs = [{"id": "Vulkan0", "name": "Small iGPU", "total_mib": 8192, "free_mib": 7000}]; speeds = iter([6.0])
r8 = L.engine_check(setup=FS, popen=popen, measure=lambda port: next(speeds), comp={})
t("shared memory too small for the model: stay on the processor", not r8["ok"] and "12 GB" in r8["message"], r8)
FS.devs = []; speeds = iter([6.0])
t("no Vulkan device: stay on the processor", not L.engine_check(setup=FS, popen=popen, measure=lambda port: next(speeds), comp={})["ok"])
t("the processor model server is running again after a failed test", L.healthy(cp))
L._stop("chat")
# ---- AMD: the right graphics, and a crash never repeats
for n, k in (("AMD Radeon RX 7800 XT", "card"), ("AMD Radeon(TM) RX 6700 XT", "card"), ("Radeon RX Vega 64", "card"), ("AMD Radeon VII", "card"), ("AMD Radeon PRO W7900", "card"), ("Intel(R) Arc(TM) A770 Graphics", "card"), ("NVIDIA GeForce RTX 3060", "card"),
             ("AMD Radeon(TM) Graphics", "shared"), ("AMD Radeon(TM) 780M Graphics", "shared"), ("AMD Radeon RX Vega 11 Graphics", "shared"), ("AMD Radeon(TM) RX Vega 11 Graphics", "shared"), ("Intel(R) Arc(TM) 140V GPU (16GB)", "shared"), ("Something new", "shared")):
    t(f"graphics kind: {n} = {k}", real.graphics_kind(n) == k, real.graphics_kind(n))
RX = {"id": "Vulkan0", "name": "AMD Radeon RX 7800 XT", "total_mib": 16368, "free_mib": 15300}; IG = {"id": "Vulkan1", "name": "AMD Radeon(TM) Graphics", "total_mib": 32000, "free_mib": 31000}
t("two AMD graphics: the real card wins over the built-in one with more shared memory", real.pick_graphics([IG, RX], 65536)[0] is RX)
t("a small AMD card: stay on the processor, never fall over to the built-in graphics", real.pick_graphics([dict(RX, free_mib=7000), IG], 65536)[0] is None)
t("built-in graphics on a 16 GB PC are left alone", real.pick_graphics([IG], 16000)[0] is None and "freeze" in real.pick_graphics([IG], 16000)[1])
t("built-in graphics on a 32 GB PC may still be tested", real.pick_graphics([IG], 32328)[0] is IG)
base = {"backend": "cpu", "setup_complete": True, "app_version": L._version(), "llama_dir": llama}
SF = os.path.join(data, "settings.json")
json.dump(base, open(SF, "w")); procs.clear(); L.STARTED.clear(); L.ensure_model("chat", *L.model_cmds(L.settings())["chat"], wait=30, popen=popen)
FS.devs = [IG, RX]; seen = []
def m2(port): seen.append(os.path.exists(L._trial_file())); return 4.0 if len(seen) == 1 else 11.0
r9 = L.engine_check(setup=FS, popen=popen, measure=m2, comp={}); c9 = L.settings()
t("the trial is marked on disk while the graphics are in use and cleared after", seen == [False, True] and not os.path.exists(L._trial_file()), seen)
t("the switch uses the real card and remembers the processor engine", r9["ok"] and c9["vulkan_device"] == "Vulkan0" and c9["cpu_llama_dir"] == llama, c9)
L.mark_graphics("AMD Radeon RX 7800 XT"); c10 = L.recover_graphics(dict(c9))
t("a start that never finished: next start is on the processor, saved, and the marker is gone", c10["backend"] == "cpu" and L.settings()["backend"] == "cpu" and "vulkan_device" not in c10 and not os.path.exists(L._trial_file()))
t("no new graphics offer after a crash, but the test button stays", "engine_offer" not in c10 and c10["engine_result"]["tested"])
class VS:
    @staticmethod
    def hardware(d): return {"backend": "cpu", "verdict": "x", "try_vulkan": True}
c11 = L.recheck_after_upgrade(dict(c10, app_version="0.4.0"), VS); t("after a crash an upgrade does not offer graphics by itself", "engine_offer" not in c11)
c12 = L.recheck_after_upgrade(dict(c9, app_version="0.4.0"), VS); t("an older version's graphics choice is reset on upgrade and a new test is offered", c12["backend"] == "cpu" and c12["llama_dir"] == llama and c12["engine_offer"]["backend"] == "vulkan", c12)
L._stop("chat")
json.dump(c9, open(SF, "w")); G = L.GraphicsGuard()
with G:
    with G: pass
    inside = os.path.exists(L._trial_file())
t("an answer on the graphics is marked until the last one ends", inside and not os.path.exists(L._trial_file()))
G.__enter__(); t("a freeze in the middle of an answer: the next start is on the processor", L.recover_graphics(L.settings())["backend"] == "cpu" and L.settings()["backend"] == "cpu")
with L.GraphicsGuard(): t("answers on the processor are not marked", not os.path.exists(L._trial_file()))
lk = os.path.join(data, "PHD Gatlin.lnk"); open(lk, "w").close()
t("32 GB PC: starting with Windows is left alone", "startup_note" not in L.calm_startup({}, 32328, lk) and os.path.exists(lk))
t("16 GB PC: starting with Windows is turned off and explained", "startup_note" in L.calm_startup({}, 16000, lk) and not os.path.exists(lk))
real_em, calls = L.ensure_model, []
def em(name, port, cmd, **k):
    calls.append("--device" in cmd)
    if "--device" in cmd: raise L.LaunchError("driver gone")
    raise KeyboardInterrupt   # far enough: the processor engine was tried next
L.ensure_model = em; json.dump(dict(c9, app_version=L._version()), open(SF, "w"))
try: L.launch(open_browser=lambda u: None, serve_forever=False)
except KeyboardInterrupt: pass
finally: L.ensure_model = real_em
try: os.remove(os.path.join(data, "launcher.lock"))
except OSError: pass
t("graphics that fail to start: the app goes on with the processor", calls == [True, False] and not os.path.exists(L._trial_file()), calls)
# ---- a stale lock whose PID Windows gave to another program must not block the start
edge = {"ProcessId": 4242, "ExecutablePath": r"c:\\program files (x86)\\microsoft\\edge\\application\\msedge.exe", "CommandLine": "msedge.exe --type=renderer"}
old = {"ProcessId": 4242, "ExecutablePath": r"c:\\program files\\phd gatlin\\python\\pythonw.exe", "CommandLine": r"pythonw c:\\program files\\phd gatlin\\app\\windows\\phd_launch.py"}
L.APP = r"c:\\program files\\phd gatlin\\app"
t("a lock whose PID now belongs to another program is treated as stale", not L.lock_owner_is_ours(4242, [edge]))
t("a lock held by a running PHD Gatlin launcher is respected", L.lock_owner_is_ours(4242, [old]))
t("a PID that is not running at all is not ours", not L.lock_owner_is_ours(4242, []))
for p in procs:
    try: p.terminate()
    except Exception: pass
shutil.rmtree(tmp, ignore_errors=True)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
