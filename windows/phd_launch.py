"""PHD Gatlin launcher (Windows one-PC edition; also runs on Linux for tests).

Start-up order: one launcher at a time (lock file) -> refresh the phd.home.arpa certificate if it is near expiry ->
the two local model servers (expert model on 8091, embedder on 8092), each started ONLY if its port is free; a healthy
server already on the port is reused, and a port held by something else stops the launch with a plain message
(never a second copy: a stale one once held 10 GB of graphics memory) -> the PHD Gatlin page over HTTPS -> the browser.
Model flags mirror Pin 0's (web/server.py) so behaviour matches what has run on real boxes.
"""
import http.server, json, os, re, secrets, socket, ssl, subprocess, sys, threading, time, urllib.request, webbrowser, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.dirname(HERE)
DATA = os.environ.get("PHD_HOME") or os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PHD Gatlin")
LLAMA_DIR = os.environ.get("PHD_LLAMA_DIR") or os.path.join(APP, "llama")
EXE = ".exe" if os.name == "nt" else ""
CHAT_PORT, EMBED_PORT = int(os.environ.get("PHD_CHAT_PORT", "8091")), int(os.environ.get("PHD_EMBED_PORT", "8092"))

class LaunchError(Exception):
    pass

STARTED = {}    # name -> Popen of the model servers THIS launcher started (Quit stops only these)

def _plog():
    return _load("phd_log", os.path.join(APP, "harness", "phd_log.py"))

def LOG():
    return _plog().get("launcher", DATA)

def _load(name, path):
    sp = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m

_SAFE = _load("phd_setup_files", os.path.join(HERE, "phd_setup.py"))
def _save_json(path, obj):
    """Saved in one step, so a crash or power cut can't leave half a settings file (which would look like a new install)."""
    return _SAFE.save_json(path, obj)

def settings():
    return _SAFE.load_json(os.path.join(DATA, "settings.json"))

def model_key():
    """A random key for the two model servers, kept on this PC, so other programs and web pages can't use them."""
    f = os.path.join(DATA, "model.key")
    try: k = open(f).read().strip()
    except OSError: k = ""
    if len(k) < 32:
        k = secrets.token_hex(24)
        with open(f, "w") as h: h.write(k)
    os.environ["LLAMA_API_KEY"] = k; return k
def _auth(): return {"Authorization": "Bearer " + os.environ["LLAMA_API_KEY"]} if os.environ.get("LLAMA_API_KEY") else {}

LOADING_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>PHD Gatlin is starting</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#12161B;color:#F3F6F8;font:20px/1.6 "Segoe UI",system-ui,sans-serif}main{max-width:34rem;padding:2rem}
h1{font-size:2rem;margin:.6rem 0}i{display:block;width:3rem;height:3rem;border:6px solid #6E7C8A;border-top-color:#FFC978;border-radius:50%;animation:s 1s linear infinite}@keyframes s{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){i{animation:none}}p{color:#C9D2DA}</style><main><i></i><h1>Starting PHD Gatlin</h1>
<p role="status">Loading the AI model into memory. This happens once each time you open the app, usually in under a minute. This page opens the app by itself.</p><p id="t"></p></main>
<script>let n=0;setInterval(async()=>{n+=1;document.getElementById("t").textContent=n+" seconds";if(n%2)return;try{const r=await fetch("/api/me",{cache:"no-store"});if(r.status!==503)location.reload()}catch{}},1000)</script></html>"""

def loading_page(cdir, ports):
    """A small page on the app's own address while the model loads, so the browser never shows an error. Returns (server, port) or (None, None)."""
    class P(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            api = self.path.startswith("/api/"); b = b"{}" if api else LOADING_PAGE.encode()
            self.send_response(503 if api else 200); self.send_header("Content-Type", "application/json" if api else "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store"); self.send_header("Connection", "close"); self.end_headers(); self.wfile.write(b)
    for p in ports:
        if port_open(p): continue
        try:
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", p), P)
            cx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); cx.load_cert_chain(os.path.join(cdir, "leaf.crt"), os.path.join(cdir, "leaf.key"))
            srv.socket = cx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False); srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start(); return srv, srv.server_address[1]
        except Exception: continue
    return None, None

def port_open(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0

def healthy(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r: return r.status == 200
    except Exception:
        return False

def model_ok(port, expect):
    """True only if the server on port lists a model whose id contains expect (e.g. gpt-oss-20b)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/models", headers=_auth()), timeout=3) as r: j = json.load(r)
    except Exception: return False
    ids = [str(d.get("id", "")) for d in (j.get("data") or [])] + [str(d.get("model", d.get("name", ""))) for d in (j.get("models") or [])]
    return any(expect.lower() in i.lower() for i in ids)

def model_cmds(cfg):
    llama = os.path.join(os.environ.get("PHD_LLAMA_DIR") or cfg.get("llama_dir") or LLAMA_DIR, "llama-server" + EXE)
    be = cfg.get("backend"); gpu = be in ("cuda", "vulkan")
    moe = be == "cuda" or (be == "vulkan" and cfg.get("vulkan_moe_offload"))
    chat = [llama, "-m", os.path.join(DATA, "models", "gpt-oss-20b-MXFP4.gguf"), "--host", "127.0.0.1", "--port", str(CHAT_PORT),
            "-c", "8192", "--no-slots", "--cache-ram", "1024", "-ngl", "99" if gpu else "0", "-fa", "on", "--jinja"] + (["--n-cpu-moe", "4"] if moe else []) \
           + (["--device", cfg["vulkan_device"]] if be == "vulkan" and cfg.get("vulkan_device") else [])
    emb = [llama, "-m", os.path.join(DATA, "models", "embeddinggemma-300M-Q8_0.gguf"), "--host", "127.0.0.1", "--port", str(EMBED_PORT),
           "--embedding", "-ngl", "0", "-c", "2048", "--no-slots"]
    if not gpu and os.path.basename(os.path.dirname(llama)) == "vulkan": chat += ["--device", "none"]; emb += ["--device", "none"]   # no processor build on this PC: the graphics build, kept off the graphics
    return {"chat": (CHAT_PORT, chat), "embed": (EMBED_PORT, emb)}

# ------------------------------------------------------------------ graphics safety: a crash must never repeat itself
def _trial_file(): return os.path.join(DATA, "graphics-starting.json")
def mark_graphics(device):
    """Written to disk BEFORE the model touches the graphics, removed once it works. Still there at the next start = the PC or the app went down."""
    with open(_trial_file(), "w") as f: json.dump({"device": device, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, f); f.flush(); os.fsync(f.fileno())
def clear_graphics():
    try: os.remove(_trial_file())
    except OSError: pass

class GraphicsGuard:
    """Marks the disk while an answer uses Intel or AMD graphics, so a freeze or restart in the middle of one is noticed at the next start."""
    def __init__(self): self.n = 0; self.lock = threading.Lock()
    def __enter__(self):
        with self.lock:
            self.n += 1
            if self.n == 1:
                try:
                    c = settings()
                    if c.get("backend") == "vulkan": mark_graphics(c.get("vulkan_device"))
                except OSError: pass
        return self
    def __exit__(self, *a):
        with self.lock:
            self.n -= 1
            if self.n == 0:
                try:
                    if settings().get("backend") == "vulkan": clear_graphics()
                except Exception: pass   # never lose the finished answer; a marker left behind only means the processor next time
        return False

LOW_RAM_MIB = 23 * 1024   # below a "24 GB" PC the 12 GB model takes most of the memory
def _startup_link(): return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "PHD Gatlin.lnk")
def calm_startup(cfg, ram, link=None):
    """On a PC with little memory, loading the model at every sign-in can make Windows crawl. Turn that off once, and say so."""
    link = link or _startup_link()
    if ram and ram < LOW_RAM_MIB and os.path.isfile(link):
        try: os.remove(link)
        except OSError: return cfg
        cfg["startup_note"] = "PHD Gatlin no longer starts with Windows on this PC, because the model needs most of its memory. Open it from the Start menu when you want it, and quit it when you're done."
    return cfg

def to_processor(cfg, why):
    """Go back to the processor engine and forget the graphics choice."""
    c = dict(cfg); old = c.get("llama_dir")
    for k in ("vulkan_device", "vulkan_moe_offload"): c.pop(k, None)
    for d in (c.pop("cpu_llama_dir", None), os.path.join(DATA, "engines", "cpu"), os.path.join(DATA, "llama"), old):
        if d and os.path.exists(os.path.join(d, "llama-server" + EXE)): c["llama_dir"] = d; break
    c["backend"] = "cpu"; c["graphics_note"] = why
    return c

def recover_graphics(cfg):
    """Start-up check: if the last graphics start never finished, stay on the processor until the person asks for a new test."""
    if not os.path.exists(_trial_file()): return cfg
    c = to_processor(cfg, "The last time PHD Gatlin used your graphics, it or the PC stopped before it finished. It now runs on the processor and will not use the graphics again unless you choose Test my graphics.")
    c.pop("engine_offer", None); c["graphics_crashed"] = True
    c["engine_result"] = {"tested": True, "ok": False, "message": c["graphics_note"]}   # keeps the "Test my graphics again" button
    try: _plog().step(LOG(), "graphics.recovered_after_crash", was=cfg.get("backend"))
    except Exception: pass
    _save_json(os.path.join(DATA, "settings.json"), c); clear_graphics()
    return c

def ensure_model(name, port, cmd, wait=600, popen=subprocess.Popen):
    """Reuse a healthy server; refuse a port held by something else; otherwise start exactly one and wait for it."""
    if healthy(port):
        exp = {"chat": "gpt-oss-20b", "embedder": "embeddinggemma"}.get(name)
        if exp and not model_ok(port, exp): raise LaunchError(f"Port {port} answers, but it is not serving {exp}. PHD Gatlin did not use it.")
        return "reused"
    if port_open(port):
        raise LaunchError(f"Port {port} is in use by another program, so PHD Gatlin did not start a second model server. Close that program or restart the PC, then open PHD Gatlin again.")
    path = os.path.join(DATA, f"{name}-server.log")
    try:
        if os.path.getsize(path) > 4_000_000: os.replace(path, path + ".1")   # keep model server logs size-capped
    except OSError:
        pass
    log = open(path, "ab")
    flags = 0x08000000 | 0x00004000 if os.name == "nt" else 0   # CREATE_NO_WINDOW + BELOW_NORMAL_PRIORITY_CLASS: Windows and other programs go first
    proc = popen(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=flags) if os.name == "nt" else popen(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
    STARTED[name] = proc
    t0 = time.time()
    while time.time() - t0 < wait:
        if healthy(port):
            try: _plog().step(LOG(), "model.started", name=name, port=port, seconds=round(time.time() - t0, 1))
            except Exception: pass
            return "started"
        if getattr(proc, "poll", lambda: None)() is not None:
            raise LaunchError(f"The {name} model server stopped while starting (code {proc.poll()}). See {name}-server.log in {DATA}.")
        time.sleep(1)
    raise LaunchError(f"The {name} model did not come up within {wait // 60} minutes. See {name}-server.log in {DATA}.")

class Lock:
    """One launcher at a time. A second launch just opens the browser to the running page."""
    def __init__(self, path): self.path = path; self.fd = None
    def acquire(self):
        try:
            self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(self.fd, str(os.getpid()).encode()); return True
        except FileExistsError:
            try: pid = int(open(self.path).read().strip() or 0)
            except (OSError, ValueError): pid = 0
            if pid and _alive(pid) and lock_owner_is_ours(pid): return False
            os.remove(self.path); return self.acquire()   # stale lock: a crashed or stopped launcher, or its PID now used by another program
    def release(self):
        if self.fd is not None: os.close(self.fd); self.fd = None
        try: os.remove(self.path)
        except OSError: pass

def _alive(pid):
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try: os.kill(pid, 0)
    except OSError: return False
    try: return open(f"/proc/{pid}/stat").read().split(")")[-1].split()[0] != "Z"   # an exited child not yet reaped is not running
    except (OSError, IndexError): return True

# ------------------------------------------------------------------ an older copy still running (upgrade over the top)
def running_info():
    try: return json.load(open(os.path.join(DATA, "running.json")))
    except (OSError, ValueError): return {}

def _win_procs(run=subprocess.run):
    """PID, parent, path and command line of python and llama-server processes (Windows), as plain dicts."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe' OR Name='llama-server.exe'\" | "
          "Select-Object ProcessId,ParentProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress")
    try:
        out = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, timeout=30).stdout.strip()
        j = json.loads(out) if out else []
        return j if isinstance(j, list) else [j]
    except Exception:
        return []

def ours(p, app=None, data=None):
    """Only PHD Gatlin's own processes: our launcher script, or a llama-server under our install or data folder."""
    app = (app or APP).lower().rstrip("\\/"); data = (data or DATA).lower().rstrip("\\/")
    install = re.split(r"[\\/](?=[^\\/]*$)", app)[0] if re.search(r"[\\/]", app) else app   # Program Files\PHD Gatlin (app's parent)
    exe = str(p.get("ExecutablePath") or "").lower(); cmd = str(p.get("CommandLine") or "").lower()
    if not install or not data: return False
    if "phd_launch.py" in cmd and (app in cmd or exe.startswith(install)): return True
    if exe.endswith("llama-server.exe") and (exe.startswith(data) or exe.startswith(install)): return True
    return False

def stop_old(pid, run=subprocess.run, procs=None, kill=None):
    """Stop an older PHD Gatlin that is still running, and only its own processes. Returns the PIDs stopped."""
    info = running_info(); stopped = []
    if os.name == "nt":
        plist = procs if procs is not None else _win_procs(run)
        targets = {int(p["ProcessId"]) for p in plist if ours(p) and (int(p["ProcessId"]) == pid or "llama-server" in str(p.get("ExecutablePath") or "").lower())}
        targets |= {int(x) for x in (info.get("children") or []) if lock_owner_is_ours(int(x), plist)}   # only if still ours
        for t in sorted(targets):
            (kill or (lambda q: run(["taskkill", "/PID", str(q), "/T", "/F"], capture_output=True, text=True)))(t); stopped.append(t)
    else:
        import signal
        for t in [pid] + [int(x) for x in (info.get("children") or [])]:
            try: (kill or (lambda q: os.kill(q, signal.SIGTERM)))(t); stopped.append(t)
            except OSError: pass
    t0 = time.time()
    while time.time() - t0 < 15 and _alive(pid): time.sleep(0.5)
    try: os.remove(os.path.join(DATA, "running.json"))
    except OSError: pass
    try: _plog().step(LOG(), "upgrade.stopped_old", old_version=info.get("version") or "0.2.0 or earlier", stopped=len(stopped))
    except Exception: pass
    return stopped

def lock_owner_is_ours(pid, procs=None):
    """A lock or run file only names a PID. After the old launcher is stopped (an upgrade, a crash, a reboot) Windows can
    give that number to any other program, so check that the process really is PHD Gatlin before trusting it."""
    if os.name != "nt" and procs is None: return True
    plist = procs if procs is not None else _win_procs()
    return any(int(p.get("ProcessId") or 0) == int(pid) and ours(p) for p in plist)

def quit_app(lock=None, exit=os._exit):
    """Quit button: stop the model servers this launcher started, clear the run file and the lock, then exit."""
    for name, proc in list(STARTED.items()):
        try:
            proc.terminate(); proc.wait(timeout=8)
        except Exception:
            try: proc.kill()
            except Exception: pass
        STARTED.pop(name, None)
    try: os.remove(os.path.join(DATA, "running.json"))
    except OSError: pass
    if lock: lock.release()
    try: _plog().step(LOG(), "quit.done")
    except Exception: pass
    exit(0)

def recheck_after_upgrade(cfg, setup):
    """First start of a new version on a PC that finished setup before: check the hardware again and offer a better engine."""
    ver = _version()
    if cfg.get("app_version") == ver: return cfg
    if cfg.get("setup_complete"): cfg["upgraded_from"] = cfg.get("app_version") or "0.2.0 or earlier"
    try:
        hw = setup.hardware(DATA)
        cfg["hardware_check"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "suggested": hw.get("backend"), "verdict": hw.get("verdict")}
        if cfg.get("backend") == "vulkan":   # chosen by an older version, which could pick the wrong graphics on a PC with two
            cfg = to_processor(cfg, "This version checks your graphics more carefully, so it went back to the processor. Choose Test my graphics to try them again.")
        cur = cfg.get("backend") or "cpu"
        if hw.get("backend") and hw["backend"] != cur and RANK.get(hw["backend"], 0) > RANK.get(cur, 0):
            cfg["engine_offer"] = {"backend": hw["backend"], "verdict": hw.get("verdict")}
        elif hw.get("try_vulkan") and cur == "cpu" and not cfg.get("graphics_crashed") and (cfg.get("graphics_note") or not (cfg.get("engine_result") or {}).get("cpu_read_tps")):
            cfg["engine_offer"] = {"backend": "vulkan", "verdict": "Your PC has no NVIDIA card. PHD Gatlin can test your Intel or AMD graphics and use them if they are measurably faster."}
        _plog().step(LOG(), "upgrade.hardware_checked", from_version=cfg.get("upgraded_from"), to_version=ver, current=cur, suggested=hw.get("backend"))
    except Exception as e:
        try: _plog().fail(LOG(), "upgrade.hardware_check_failed", e)
        except Exception: pass
    try: calm_startup(cfg, hw.get("ram_mib"))
    except NameError: pass   # the hardware check itself failed
    cfg["app_version"] = ver
    return cfg

RANK = {"cpu": 0, "vulkan": 1, "cuda": 2}

# ------------------------------------------------------------------ Intel / AMD graphics through Vulkan, measured
VULKAN_FULL_MIB = 12600    # the whole model plus context on the graphics device

def measure_tps(port, timeout=600):
    """Tokens per second for one short fixed request (no user content)."""
    body = json.dumps({"messages": [{"role": "user", "content": "Count from 1 to 60 with spaces."}], "max_tokens": 64, "temperature": 0}).encode()
    t0 = time.time()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=body, headers={"Content-Type": "application/json", **_auth()})
    with urllib.request.urlopen(req, timeout=timeout) as r: j = json.load(r)
    tps = (j.get("timings") or {}).get("predicted_per_second")
    if not tps:
        n = (j.get("usage") or {}).get("completion_tokens") or 0; tps = n / max(time.time() - t0, 0.001)
    return round(float(tps), 2)

def measure_read(port, timeout=600):
    """How fast the model reads a brief, in tokens per second. Most of the wait before an answer is reading, not writing."""
    text = " ".join(f"Item {i}: check the {w} before you start." for i, w in enumerate(["filter", "switch", "battery", "hinge", "valve", "cable"] * 14))
    body = json.dumps({"messages": [{"role": "user", "content": text + " Reply OK."}], "max_tokens": 1, "temperature": 0, "cache_prompt": False}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=body, headers={"Content-Type": "application/json", **_auth()})
    with urllib.request.urlopen(req, timeout=timeout) as r: v = (json.load(r).get("timings") or {}).get("prompt_per_second")
    return round(float(v), 2) if v else None

def typical_seconds(read, write): return round(900 / read + 350 / write, 1)   # one brief read, one ordinary answer written

def _stop(name):
    p = STARTED.pop(name, None)
    if p is None: return
    try: p.terminate(); p.wait(timeout=15)
    except Exception:
        try: p.kill()
        except Exception: pass

def engine_check(progress=lambda **k: None, setup=None, run=subprocess.run, popen=subprocess.Popen, measure=None, comp=None):
    """Try Vulkan on this PC: the engine's own device list, a memory fit check, then a short measured test against the
    processor. Switch only if Vulkan starts and is faster; otherwise go back to the processor and say so plainly."""
    setup = setup or _load("phd_setup", os.path.join(HERE, "phd_setup.py")); measure = measure or measure_tps
    comp = comp or json.load(open(os.path.join(HERE, "components.json")))
    reads = measure_read if measure is measure_tps else (lambda port: None)
    cfg = settings(); lg = LOG(); res = {"tested": True, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    def finish(ok, msg, **kw):
        clear_graphics()
        c = settings(); c.pop("engine_offer", None); c.pop("graphics_note", None); c["engine_result"] = dict(res, ok=ok, message=msg, **kw)
        if ok: c.update(kw.get("switch", {})); c.pop("graphics_crashed", None)
        c["engine_result"].pop("switch", None)
        _save_json(os.path.join(DATA, "settings.json"), c)
        _plog().step(lg, "engine.check_done", ok=ok, **{k: v for k, v in res.items() if k != "at"})
        progress(step="done", ok=ok, message=msg); return c["engine_result"]
    try:
        progress(step="measuring the processor"); res["cpu_tps"] = measure(CHAT_PORT); res["cpu_read_tps"] = reads(CHAT_PORT)
        progress(step="downloading the graphics engine")
        vdir = setup.install_engine(DATA, comp, "vulkan", progress=lambda d, n: progress(step="downloading the graphics engine", done=d, size=n))
        progress(step="asking the graphics engine which devices it sees")
        mark_graphics("asking for the device list")
        devs = [d for d in setup.list_devices(vdir, run=run) if d["id"].startswith("Vulkan")]
        res["devices"] = [{k: d[k] for k in ("id", "name", "total_mib", "free_mib")} for d in devs]
        if not devs: return finish(False, "The graphics engine found no usable graphics device, so PHD Gatlin stays on the processor.")
        best, why = setup.pick_graphics(devs, setup._ram_mib())
        if best is None: return finish(False, why)
        res["picked"] = best["name"]
        cpu_dir = cfg.get("cpu_llama_dir") if cfg.get("backend") == "vulkan" else cfg.get("llama_dir")
        trial = dict(cfg, backend="vulkan", cpu_llama_dir=cpu_dir, llama_dir=vdir, vulkan_device=best["id"], vulkan_moe_offload=best["free_mib"] < VULKAN_FULL_MIB)
        progress(step="testing the graphics engine"); _stop("chat"); mark_graphics(best["name"])
        try:
            ensure_model("chat", *model_cmds(trial)["chat"], wait=900, popen=popen); res["vulkan_tps"] = measure(CHAT_PORT); res["vulkan_read_tps"] = reads(CHAT_PORT)
        except Exception as e:
            res["vulkan_error"] = str(e)[:200]; _stop("chat"); clear_graphics(); ensure_model("chat", *model_cmds(cfg)["chat"], wait=900, popen=popen)
            return finish(False, "The graphics engine did not start on this PC, so PHD Gatlin went back to the processor. Save a log for support if you want us to look.")
        clear_graphics()
        if res["cpu_read_tps"] and res["vulkan_read_tps"]:   # judge by the whole wait, not by writing speed alone
            a, b = typical_seconds(res["cpu_read_tps"], res["cpu_tps"]), typical_seconds(res["vulkan_read_tps"], res["vulkan_tps"])
            res["cpu_seconds"], res["vulkan_seconds"] = a, b
            if b > a * 0.9:
                _stop("chat"); ensure_model("chat", *model_cmds(cfg)["chat"], wait=900, popen=popen)
                return finish(False, f"Your graphics were not faster overall (about {b:.0f} seconds for a typical first answer, {a:.0f} on the processor), so PHD Gatlin stays on the processor.")
            return finish(True, f"Switched to your graphics: about {b:.0f} seconds for a typical first answer, down from {a:.0f} on the processor.",
                          switch={k: trial[k] for k in ("backend", "llama_dir", "cpu_llama_dir", "vulkan_device", "vulkan_moe_offload")})
        if res["vulkan_tps"] <= res["cpu_tps"] * 1.1:
            _stop("chat"); ensure_model("chat", *model_cmds(cfg)["chat"], wait=900, popen=popen)
            return finish(False, f"Your graphics were not faster ({res['vulkan_tps']} vs {res['cpu_tps']} tokens a second on the processor), so PHD Gatlin stays on the processor.")
        return finish(True, f"Switched to your graphics: {res['vulkan_tps']} tokens a second, up from {res['cpu_tps']} on the processor.",
                      switch={k: trial[k] for k in ("backend", "llama_dir", "cpu_llama_dir", "vulkan_device", "vulkan_moe_offload")})
    except Exception as e:
        try: _plog().fail(lg, "engine.check_failed", e)
        except Exception: pass
        return finish(False, f"The graphics test could not finish ({type(e).__name__}), so PHD Gatlin stays on the processor.")

def url_for(port):
    return "https://phd.home.arpa/" if port == 443 else f"https://phd.home.arpa:{port}/"

def launch(open_browser=webbrowser.open, popen=subprocess.Popen, web_ports=(443, 8443), wait=600, serve_forever=True):
    os.makedirs(DATA, exist_ok=True)
    lock = Lock(os.path.join(DATA, "launcher.lock"))
    cfg = settings(); t_start = time.time()
    if not lock.acquire():
        info = running_info()
        if info.get("version") == _version():
            u = info.get("url") or cfg.get("url") or url_for(web_ports[0]); open_browser(u); return {"status": "already running", "url": u}
        try: pid = int(open(lock.path).read().strip() or 0)
        except (OSError, ValueError): pid = 0
        stop_old(pid)
        if not lock.acquire(): raise LaunchError("An older PHD Gatlin is still running and could not be stopped. Restart the PC, then open PHD Gatlin again.")
    splash = None; opened = False
    json.dump({"pid": os.getpid(), "version": _version(), "starting": True}, open(os.path.join(DATA, "running.json"), "w"))   # a second click while the model loads must not stop this start
    try:
        setup = _load("phd_setup", os.path.join(HERE, "phd_setup.py")); cdir = os.path.join(DATA, "certs"); model_key()
        if setup.leaf_needs_renewal(cdir): setup.make_ca(cdir)
        if serve_forever:
            splash, sp = loading_page(cdir, web_ports)
            if splash:
                web_ports = (sp,) + tuple(p for p in web_ports if p != sp); opened = True
                json.dump({"pid": os.getpid(), "version": _version(), "starting": True, "url": url_for(sp)}, open(os.path.join(DATA, "running.json"), "w")); open_browser(url_for(sp))
        cfg = recheck_after_upgrade(recover_graphics(cfg), setup)
        bdir = os.path.join(DATA, "belts"); belts = os.path.isdir(bdir) and any(os.path.isdir(os.path.join(bdir, n)) and not n.startswith(".") for n in os.listdir(bdir))
        notices = []; cmds = model_cmds(cfg)
        if cfg.get("backend") == "vulkan":
            mark_graphics(cfg.get("vulkan_device"))
            try: states = {"chat": ensure_model("chat", *cmds["chat"], wait=wait, popen=popen)}; clear_graphics()
            except LaunchError as e:   # a driver update or a changed card must not keep the app from opening
                _stop("chat"); clear_graphics()
                try: _plog().fail(LOG(), "graphics.start_failed", e)
                except Exception: pass
                cfg = to_processor(cfg, "Your graphics did not start this time, so PHD Gatlin went back to the processor.")
                cmds = model_cmds(cfg); states = {"chat": ensure_model("chat", *cmds["chat"], wait=wait, popen=popen)}
        else: states = {"chat": ensure_model("chat", *cmds["chat"], wait=wait, popen=popen)}
        if cfg.get("graphics_note"): notices.append(cfg.pop("graphics_note"))   # shown once
        if cfg.get("startup_note"): notices.append(cfg.pop("startup_note"))
        emb_file = cmds["embed"][1][cmds["embed"][1].index("-m") + 1]
        if belts and os.path.exists(emb_file):
            try: states["embed"] = ensure_model("embed", *cmds["embed"], wait=min(wait, 180), popen=popen)
            except LaunchError as e:   # a broken embedder never stops the app: start without belts and explain
                states["embed"] = "failed"; notices.append(str(e))
                try: _plog().fail(LOG(), "model.embed_failed", e)
                except Exception: pass
        elif belts:
            states["embed"] = "missing"
        cfg["notices"] = notices
        os.environ["PHD_HOME"] = DATA; os.environ["PHD_TLS_CERT"] = os.path.join(cdir, "leaf.crt"); os.environ["PHD_TLS_KEY"] = os.path.join(cdir, "leaf.key")
        os.environ["PHD_CHAT_PORT"], os.environ["PHD_EMBED_PORT"] = str(CHAT_PORT), str(EMBED_PORT); os.environ["PHD_REQUIRE_EMBED"] = "1"
        _save_json(os.path.join(DATA, "settings.json"), cfg)
        web = _load("phd_server", os.path.join(APP, "web", "phd_server.py"))
        web.ON_QUIT = lambda: quit_app(lock); web.host.GRAPHICS_GUARD = GraphicsGuard()
        def start_embed():
            try: return ensure_model("embed", *model_cmds(settings())["embed"], wait=180, popen=popen) in ("started", "reused")
            except LaunchError: return False
        web.START_EMBED = start_embed
        web.ENGINE_CHECK = lambda progress: engine_check(progress=progress, popen=popen)
        if splash: splash.shutdown(); splash.server_close(); splash = None
        srv = None
        for p in web_ports:
            if port_open(p): continue
            try: srv = web.serve("127.0.0.1", p); break
            except OSError: continue
        if srv is None: raise LaunchError("No free port for the PHD Gatlin page (tried " + ", ".join(map(str, web_ports)) + ").")
        u = url_for(srv.server_address[1]); cfg["url"] = u
        _save_json(os.path.join(DATA, "settings.json"), cfg)
        json.dump({"pid": os.getpid(), "version": _version(), "url": u, "children": [getattr(p, "pid", None) for p in STARTED.values() if getattr(p, "pid", None)]},
                  open(os.path.join(DATA, "running.json"), "w"))
        try: _plog().step(LOG(), "launch.ready", seconds=round(time.time() - t_start, 1), engine=cfg.get("backend"), models=states, url_port=srv.server_address[1])
        except Exception: pass
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        if not opened: open_browser(u)
        threading.Thread(target=web.warm, daemon=True).start()
        res = {"status": "running", "url": u, "models": states, "server": srv, "lock": lock}
        if serve_forever:
            try:
                while True: time.sleep(3600)
            except KeyboardInterrupt:
                pass
        return res
    except Exception:
        if splash: splash.shutdown(); splash.server_close()
        try: os.remove(os.path.join(DATA, "running.json"))
        except OSError: pass
        lock.release(); raise

def show_message(msg):
    """A window when there is no console (the Start menu uses pythonw), otherwise the console."""
    if sys.stderr: print(msg, file=sys.stderr)
    if os.name == "nt" and sys.executable.lower().endswith("pythonw.exe"):
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "PHD Gatlin", 0x10)

def report_failure(e):
    """The Start menu uses pythonw (no console), so a start-up problem must be shown in a window and logged."""
    msg = f"PHD Gatlin could not start: {e}\n\nTo get help: Start menu > PHD Gatlin - save log for support, then send that file."
    try:
        os.makedirs(DATA, exist_ok=True); _plog().fail(LOG(), "launch.failed", e)
    except Exception:
        pass
    show_message(msg)

def open_setup(url, opener=None):
    """Open the setup page; if Windows can't open a browser, say so and show the address."""
    try: ok = (opener or webbrowser.open)(url)
    except Exception: ok = False
    if not ok: show_message("Setup is running, but no browser opened. Keep this address private, and open it in your browser on this PC:\n\n" + url)
    return bool(ok)

def first_run(opener=None):
    """No finished setup yet: open the setup wizard instead (it starts PHD Gatlin itself at the end)."""
    sw = _load("setup_server", os.path.join(HERE, "setup_server.py"))
    os.makedirs(DATA, exist_ok=True); lock = Lock(os.path.join(DATA, "setup.lock")); info = os.path.join(DATA, "setup.json")
    if not lock.acquire():   # setup is already running: show that page again, so two copies never write the same download
        try: url = json.load(open(info))["url"]; urllib.request.urlopen(url, timeout=5).read(1)
        except (OSError, ValueError, KeyError): raise LaunchError("Setup is already running but isn't answering. Restart the PC, then open PHD Gatlin again. Your progress is kept.")
        return open_setup(url, opener)
    try:
        wz = sw.Wizard(DATA); srv, url = sw.serve(wz); json.dump({"url": url}, open(info, "w"))
        try: _plog().step(LOG(), "setup.opened", next_step=wz.next_step())
        except Exception: pass
        start = wz.launch
        def done():
            start(); t = threading.Timer(60, srv.shutdown); t.daemon = True; t.start()   # setup closes itself once PHD Gatlin is starting
        wz.launch = done
        threading.Thread(target=open_setup, args=(url, opener), daemon=True).start(); srv.serve_forever()
    finally:
        try: os.remove(info)
        except OSError: pass
        lock.release()

def silent_acceptance(cfg, reg=None):
    """A silent MSI install only goes ahead when OPERATOR_ACCEPTED=1 is passed; the installer stores it in the registry.
    The first start records it here with date and version, the same as the setup checkbox."""
    if (cfg.get("operator") or {}).get("accepted"): return cfg
    v = reg() if reg else _reg_flag()
    if v == "1":
        rec = {"accepted": True, "text": OPERATOR_TEXT, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "version": _version(), "via": "silent install (OPERATOR_ACCEPTED=1)"}
        os.makedirs(DATA, exist_ok=True); _save_json(os.path.join(DATA, "operator_acceptance.json"), rec)
        cfg["operator"] = rec; _save_json(os.path.join(DATA, "settings.json"), cfg)
    return cfg
def _reg_flag():
    if os.name != "nt": return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Indica Independent Media\PHD Gatlin") as k: return str(winreg.QueryValueEx(k, "operator_accepted")[0])
    except OSError: return None
def _version():
    try: return open(os.path.join(APP, "VERSION")).read().strip()
    except OSError: return "unknown"
OPERATOR_TEXT = "I am installing PHD Gatlin on my own computer and I am the operator of this installation."

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--support-zip":   # Start menu: works even when PHD Gatlin will not start
        try: path = _plog().save_support_zip(DATA)
        except Exception as e: show_message(f"The support log could not be saved: {type(e).__name__}: {e}"); sys.exit(1)
        if os.name == "nt": subprocess.run(["explorer", "/select,", path])
        else: print(path)
        sys.exit(0)
    try:
        cfg = silent_acceptance(settings())
        if not cfg.get("setup_complete") or not (cfg.get("operator") or {}).get("accepted"): first_run()
        else: r = launch(); print(r["status"], r["url"])
    except Exception as e:
        report_failure(e); sys.exit(1)
