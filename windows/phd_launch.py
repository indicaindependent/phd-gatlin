"""PHD Gatlin launcher (Windows one-PC edition; also runs on Linux for tests).

Start-up order: one launcher at a time (lock file) -> refresh the phd.home.arpa certificate if it is near expiry ->
the two local model servers (expert model on 8091, embedder on 8092), each started ONLY if its port is free; a healthy
server already on the port is reused, and a port held by something else stops the launch with a plain message
(never a second copy: a stale one once held 10 GB of graphics memory) -> the PHD Gatlin page over HTTPS -> the browser.
Model flags mirror Pin 0's (web/server.py) so behaviour matches what has run on real boxes.
"""
import json, os, socket, subprocess, sys, threading, time, urllib.request, webbrowser, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.dirname(HERE)
DATA = os.environ.get("PHD_HOME") or os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PHD Gatlin")
LLAMA_DIR = os.environ.get("PHD_LLAMA_DIR") or os.path.join(APP, "llama")
EXE = ".exe" if os.name == "nt" else ""
CHAT_PORT, EMBED_PORT = int(os.environ.get("PHD_CHAT_PORT", "8091")), int(os.environ.get("PHD_EMBED_PORT", "8092"))

class LaunchError(Exception):
    pass

def _load(name, path):
    sp = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m

def settings():
    try: return json.load(open(os.path.join(DATA, "settings.json")))
    except (OSError, ValueError): return {}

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
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=3) as r: j = json.load(r)
    except Exception: return False
    ids = [str(d.get("id", "")) for d in (j.get("data") or [])] + [str(d.get("model", d.get("name", ""))) for d in (j.get("models") or [])]
    return any(expect.lower() in i.lower() for i in ids)

def model_cmds(cfg):
    llama = os.path.join(os.environ.get("PHD_LLAMA_DIR") or cfg.get("llama_dir") or LLAMA_DIR, "llama-server" + EXE)
    gpu = cfg.get("backend") == "cuda"
    chat = [llama, "-m", os.path.join(DATA, "models", "gpt-oss-20b-MXFP4.gguf"), "--host", "127.0.0.1", "--port", str(CHAT_PORT),
            "-c", "8192", "-ngl", "99" if gpu else "0", "-fa", "on", "--jinja"] + (["--n-cpu-moe", "4"] if gpu else [])
    emb = [llama, "-m", os.path.join(DATA, "models", "embeddinggemma-300M-Q8_0.gguf"), "--host", "127.0.0.1", "--port", str(EMBED_PORT),
           "--embedding", "-ngl", "0", "-c", "2048"]
    return {"chat": (CHAT_PORT, chat), "embed": (EMBED_PORT, emb)}

def ensure_model(name, port, cmd, wait=600, popen=subprocess.Popen):
    """Reuse a healthy server; refuse a port held by something else; otherwise start exactly one and wait for it."""
    if healthy(port):
        exp = {"chat": "gpt-oss-20b", "embedder": "embeddinggemma"}.get(name)
        if exp and not model_ok(port, exp): raise LaunchError(f"Port {port} answers, but it is not serving {exp}. PHD Gatlin did not use it.")
        return "reused"
    if port_open(port):
        raise LaunchError(f"Port {port} is in use by another program, so PHD Gatlin did not start a second model server. Close that program or restart the PC, then open PHD Gatlin again.")
    log = open(os.path.join(DATA, f"{name}-server.log"), "ab")
    flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    popen(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=flags) if os.name == "nt" else popen(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
    t0 = time.time()
    while time.time() - t0 < wait:
        if healthy(port): return "started"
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
            if pid and _alive(pid): return False
            os.remove(self.path); return self.acquire()   # stale lock from a crashed launcher
    def release(self):
        if self.fd is not None: os.close(self.fd); self.fd = None
        try: os.remove(self.path)
        except OSError: pass

def _alive(pid):
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try: os.kill(pid, 0); return True
    except OSError: return False

def url_for(port):
    return "https://phd.home.arpa/" if port == 443 else f"https://phd.home.arpa:{port}/"

def launch(open_browser=webbrowser.open, popen=subprocess.Popen, web_ports=(443, 8443), wait=600, serve_forever=True):
    os.makedirs(DATA, exist_ok=True)
    lock = Lock(os.path.join(DATA, "launcher.lock"))
    cfg = settings()
    if not lock.acquire():
        u = cfg.get("url") or url_for(web_ports[0]); open_browser(u); return {"status": "already running", "url": u}
    try:
        setup = _load("phd_setup", os.path.join(HERE, "phd_setup.py")); cdir = os.path.join(DATA, "certs")
        if setup.leaf_needs_renewal(cdir): setup.make_ca(cdir)
        bdir = os.path.join(DATA, "belts"); belts = os.path.isdir(bdir) and any(os.path.isdir(os.path.join(bdir, n)) for n in os.listdir(bdir))
        states = {name: ensure_model(name, port, cmd, wait=wait, popen=popen) for name, (port, cmd) in model_cmds(cfg).items() if name != "embed" or belts}   # no belts: no embedder
        os.environ["PHD_HOME"] = DATA; os.environ["PHD_TLS_CERT"] = os.path.join(cdir, "leaf.crt"); os.environ["PHD_TLS_KEY"] = os.path.join(cdir, "leaf.key")
        os.environ["PHD_CHAT_PORT"], os.environ["PHD_EMBED_PORT"] = str(CHAT_PORT), str(EMBED_PORT)
        web = _load("phd_server", os.path.join(APP, "web", "phd_server.py"))
        srv = None
        for p in web_ports:
            if port_open(p): continue
            try: srv = web.serve("127.0.0.1", p); break
            except OSError: continue
        if srv is None: raise LaunchError("No free port for the PHD Gatlin page (tried " + ", ".join(map(str, web_ports)) + ").")
        u = url_for(srv.server_address[1]); cfg["url"] = u
        json.dump(cfg, open(os.path.join(DATA, "settings.json"), "w"), indent=1)
        threading.Thread(target=srv.serve_forever, daemon=True).start(); open_browser(u)
        res = {"status": "running", "url": u, "models": states, "server": srv, "lock": lock}
        if serve_forever:
            try:
                while True: time.sleep(3600)
            except KeyboardInterrupt:
                pass
        return res
    except Exception:
        lock.release(); raise

def report_failure(e):
    """The Start menu uses pythonw (no console), so a start-up problem must be shown in a window and logged."""
    msg = f"PHD Gatlin could not start: {e}"
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(os.path.join(DATA, "launcher.log"), "a", encoding="utf-8") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass
    if sys.stderr: print(msg, file=sys.stderr)
    if os.name == "nt" and sys.executable.lower().endswith("pythonw.exe"):
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "PHD Gatlin", 0x10)

def first_run():
    """No finished setup yet: open the setup wizard instead (it starts PHD Gatlin itself at the end)."""
    sw = _load("setup_server", os.path.join(HERE, "setup_server.py"))
    wz = sw.Wizard(DATA); srv, url = sw.serve(wz); webbrowser.open(url); srv.serve_forever()

def silent_acceptance(cfg, reg=None):
    """A silent MSI install only goes ahead when OPERATOR_ACCEPTED=1 is passed; the installer stores it in the registry.
    The first start records it here with date and version, the same as the setup checkbox."""
    if (cfg.get("operator") or {}).get("accepted"): return cfg
    v = reg() if reg else _reg_flag()
    if v == "1":
        rec = {"accepted": True, "text": OPERATOR_TEXT, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "version": _version(), "via": "silent install (OPERATOR_ACCEPTED=1)"}
        os.makedirs(DATA, exist_ok=True); json.dump(rec, open(os.path.join(DATA, "operator_acceptance.json"), "w"), indent=1)
        cfg["operator"] = rec; json.dump(cfg, open(os.path.join(DATA, "settings.json"), "w"), indent=1)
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
    cfg = silent_acceptance(settings())
    if not cfg.get("setup_complete") or not (cfg.get("operator") or {}).get("accepted"):
        first_run(); sys.exit(0)
    try:
        r = launch(); print(r["status"], r["url"])
    except Exception as e:
        report_failure(e); sys.exit(1)
