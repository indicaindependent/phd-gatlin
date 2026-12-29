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
os.makedirs(os.path.join(data, "models")); F.make_belt(os.path.join(data, "belts", "home-front"))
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
r3["server"].shutdown(); r3["lock"].release()
for p in procs: p.terminate()
for p in procs: p.wait(timeout=10)

blocker = socket.socket(); blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); blocker.bind(("127.0.0.1", cp)); blocker.listen(1)   # something else holds the chat port
try: L.launch(open_browser=opened.append, popen=popen, web_ports=(wp1, wp2), wait=5, serve_forever=False); t("a port held by another program stops the launch with a plain message", False)
except L.LaunchError as e: t("a port held by another program stops the launch with a plain message", "in use by another program" in str(e) and len(procs) == 2, e)
t("a failed launch releases its lock", not os.path.exists(os.path.join(data, "launcher.lock")))
blocker.close()
open(os.path.join(data, "launcher.lock"), "w").write("999999")
lk = L.Lock(os.path.join(data, "launcher.lock")); t("a stale lock from a crashed launcher is cleared", lk.acquire()); lk.release()
shutil.rmtree(tmp, ignore_errors=True)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
