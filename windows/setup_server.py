"""PHD Gatlin setup wizard: a local page (http://127.0.0.1:<port>/?t=<token>) that walks one PC through setup.

Steps: 1 Welcome  2 This PC (hardware verdict)  3 Belts  4 Downloads (resumable, SHA-256 checked)
       5 Address and padlock (local certificates, then ONE Windows admin prompt)  6 Passphrase  7 Start with Windows  8 Done
Only this machine can reach it (127.0.0.1), and every API call needs the random token from the URL the installer opened.
"""
import functools, hmac, importlib.util, json, os, secrets, shutil, subprocess, sys, threading, time, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.dirname(HERE)
def _load(name, path):
    sp = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
S = _load("phd_setup", os.path.join(HERE, "phd_setup.py"))
L = _load("phd_log_setup", os.path.join(APP, "harness", "phd_log.py"))
W = _load("phd_server_for_pass", os.path.join(APP, "web", "phd_server.py"))

OPERATOR_TEXT = "I am installing PHD Gatlin on my own computer and I am the operator of this installation."
def app_version():
    try: return open(os.path.join(APP, "VERSION")).read().strip()
    except OSError: return "unknown"

LOW_RAM_MIB = 23 * 1024   # same line as the launcher: below a "24 GB" PC, PHD Gatlin doesn't start with Windows

def elevate_error(code):
    """Plain words for how the elevated step ended. code is the process exit code."""
    code &= 0xFFFFFFFF
    if code == 1223: return "The Windows permission request was closed or timed out. Press the button again and choose Yes. If you don't see the request, look for a flashing shield in the taskbar."
    if code in S.ADMIN_ERRORS: return S.ADMIN_ERRORS[code]
    if code >= 0xC0000000:
        return (f"Windows could not run the admin step (error 0x{code:08x}). To see if this affects other programs too, right-click Windows PowerShell in the Start menu and choose "
                "Run as administrator. If that fails as well, Windows itself needs fixing first, and reinstalling PHD Gatlin won't help.")
    return f"Windows did not finish the admin step (code {code}). You can try again."

def needs_operator(f):
    """No setup step runs until the operator statement is accepted, however it is called."""
    @functools.wraps(f)
    def g(self, *a, **k):
        if not self.accepted(): raise ValueError("Tick the operator statement first.")
        return f(self, *a, **k)
    return g

class Wizard:
    def __init__(self, data, components=None, belts_src=None, run=subprocess.run, opener=None, on_windows=None):
        self.data = data; self.token = secrets.token_urlsafe(24); self.run = run; self.opener = opener
        self.comp = components or json.load(open(os.path.join(HERE, "components.json")))
        self.belts_src = belts_src or os.path.join(APP, "belts")
        self.win = (os.name == "nt") if on_windows is None else on_windows
        self.progress = {"state": "idle", "files": {}, "error": None}; self.lock = threading.Lock()
        self.launch = self._launch_default
        os.makedirs(data, exist_ok=True)

    # settings.json is shared with the launcher
    _saving = threading.RLock()
    def settings(self):
        with self._saving: return S.load_json(os.path.join(self.data, "settings.json"))
    def save(self, **kw):
        with self._saving:   # a download thread and the page can save at the same moment
            s = self.settings(); s.update(kw); S.save_json(os.path.join(self.data, "settings.json"), s); return s

    def operator(self, accepted, text):
        """Required before anything else. Recorded on this computer with date, time and app version."""
        if accepted is not True or text != OPERATOR_TEXT: raise ValueError("Tick the operator statement to continue.")
        rec = {"accepted": True, "text": OPERATOR_TEXT, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "version": app_version(), "via": "setup"}
        S.save_json(os.path.join(self.data, "operator_acceptance.json"), rec); self.save(operator=rec); return {"ok": True}
    def accepted(self): return bool((self.settings().get("operator") or {}).get("accepted"))

    def log(self, name, **facts):
        try: L.step(L.get("setup", self.data), name, **facts)
        except Exception: pass

    def next_step(self):
        """Where setup should open: the first step that isn't finished on this PC."""
        s = self.settings()
        if not self.accepted(): return 1
        if not s.get("hardware_ok"): return 2
        def there(key, f):
            if key not in ("chat", "embed"): return True
            p = os.path.join(self.data, "models", f["name"]); return os.path.isfile(p) and os.path.getsize(p) == f["size"]
        if not s.get("llama_dir") or not os.path.isdir(s["llama_dir"]) or not all(there(k, f) for k, f in self.plan()): return 3
        if not (s.get("elevated") and s.get("root_sha256")): return 4
        if not s.get("passphrase_set"): return 5
        return 6 if s.get("start_with_windows") is None else 7

    @needs_operator
    def hardware(self):
        h = S.hardware(self.data, run=self.run); self.save(backend=h["backend"], hardware_ok=bool(h.get("ok"))); self.log("hardware", backend=h["backend"], ok=bool(h.get("ok")), ram_mib=S._ram_mib()); return h


    def plan(self):
        s = self.settings(); lc = self.comp["llama_cpp"]["files"]
        files = [("llama", lc["cuda"]), ("cudart", lc["cudart"])] if s.get("backend") == "cuda" else [("llama", lc["cpu"])]
        return files + [("chat", self.comp["models"]["chat"])] + ([("embed", self.comp["models"]["embed"])] if s.get("belts") else [])   # the embedder only routes optional belts

    @needs_operator
    def start_downloads(self):
        with self.lock:
            if self.progress["state"] == "running": return self.progress
            self.progress = {"state": "running", "files": {k: {"name": f["name"], "done": 0, "size": f["size"]} for k, f in self.plan()}, "error": None}
        threading.Thread(target=self._download_all, daemon=True).start(); return self.progress

    def _download_all(self):
        try:
            mdir = os.path.join(self.data, "models"); ldir = os.path.join(self.data, "llama"); ddir = os.path.join(self.data, "downloads")
            for d in (mdir, ldir, ddir): os.makedirs(d, exist_ok=True)
            for key, f in self.plan():
                dest = os.path.join(mdir if key in ("chat", "embed") else ddir, f["name"])
                def prog(done, size, key=key): self.progress["files"][key]["done"] = done
                S.download(f["url"], dest, f["sha256"], f["size"], progress=prog, opener=self.opener)
                self.progress["files"][key]["done"] = f["size"]
                if key in ("llama", "cudart"):
                    with zipfile.ZipFile(dest) as z:
                        for i in z.infolist():
                            n = i.filename
                            if i.is_dir() or n.startswith("/") or ".." in n.replace("\\", "/").split("/"): continue
                            target = os.path.join(ldir, os.path.basename(n))     # llama.cpp zips are flat: exe + dlls
                            with open(target, "wb") as out: out.write(z.read(i))
            self.save(llama_dir=ldir); self.progress["state"] = "done"; self.log("downloads.done")
        except Exception as e:
            self.log("downloads.failed", error=f"{type(e).__name__}: {e}"); self.progress.update(state="error", error=str(e))

    @needs_operator
    def certs(self):
        c = S.make_ca(os.path.join(self.data, "certs")); self.save(root_sha256=c["root_sha256"]); return {"root_sha256": c["root_sha256"]}

    @needs_operator
    def elevate(self):
        """The ONE admin prompt: trust the root, add the hosts line, Firefox policy. Runs this same Python elevated."""
        cdir = os.path.join(self.data, "certs")
        if not self.win: return {"ok": False, "error": "This step runs on Windows."}
        ps = ("try {{ $p = Start-Process -FilePath '{py}' -ArgumentList @('\"{script}\"','admin-apply','\"{cdir}\"') -WorkingDirectory '{wd}' -Verb RunAs -Wait -PassThru -WindowStyle Hidden -ErrorAction Stop; exit $p.ExitCode }} "
              "catch {{ $m = $_.Exception.Message; Write-Output $m; if ($m.Contains((New-Object ComponentModel.Win32Exception 1223).Message)) {{ exit 1223 }}; exit 1 }}"
              .format(py=sys.executable.replace("'", "''"), wd=os.path.dirname(sys.executable).replace("'", "''"), script=os.path.join(HERE, "phd_setup.py").replace("'", "''"), cdir=cdir.replace("'", "''")))
        r = self.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], capture_output=True, text=True, errors="replace")
        if r.returncode != 0:
            self.log("admin_step.failed", code=r.returncode & 0xFFFFFFFF, hex=f"0x{r.returncode & 0xFFFFFFFF:08x}", windows_said=(r.stdout or r.stderr or "").strip()[:300])
            return {"ok": False, "error": elevate_error(r.returncode)}
        self.log("admin_step.done"); self.save(elevated=True); return {"ok": True}

    @needs_operator
    def passphrase(self, p):
        if len(p) < 12: raise ValueError("Use at least 12 characters.")
        f = os.path.join(self.data, "pass.json"); S.save_json(f, W.hash_pass(p))
        try: os.chmod(f, 0o600)
        except OSError: pass
        self.save(passphrase_set=True); return {"ok": True}

    @needs_operator
    def startup(self, on):
        """Start PHD Gatlin when you sign in to Windows: a shortcut in your own Startup folder (no admin needed)."""
        if not self.win: self.save(start_with_windows=bool(on)); return {"ok": True, "simulated": True}
        lnk = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "PHD Gatlin.lnk")
        if on:
            ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{l}');$s.TargetPath='{py}';$s.Arguments='\"{la}\"';$s.WindowStyle=7;$s.Save()"
                  .format(l=lnk.replace("'", "''"), py=sys.executable.replace("python.exe", "pythonw.exe").replace("'", "''"), la=os.path.join(HERE, "phd_launch.py").replace("'", "''")))
            r = self.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
            if r.returncode != 0: return {"ok": False, "error": "Could not add the startup shortcut."}
        elif os.path.exists(lnk): os.remove(lnk)
        self.save(start_with_windows=bool(on)); return {"ok": True}

    def state(self):
        s = self.settings()
        return {"operator_text": OPERATOR_TEXT, "operator_accepted": self.accepted(), "next_step": self.next_step(), "startup_advised": not (0 < S._ram_mib() < LOW_RAM_MIB), "settings": {k: s.get(k) for k in ("backend", "belts", "llama_dir", "root_sha256", "elevated", "passphrase_set", "start_with_windows", "setup_complete")},
                "progress": self.progress}

    @needs_operator
    def finish(self):
        s = self.settings(); missing = (["operator"] if not self.accepted() else []) + [k for k in ("backend", "llama_dir", "root_sha256", "passphrase_set") if not s.get(k)]
        if self.win and not s.get("elevated"): missing.append("elevated")
        if missing: raise ValueError("Not finished yet: " + ", ".join(missing))
        self.save(setup_complete=True); self.log("finished")
        if self.launch: self.launch()
        return {"ok": True}

    def _launch_default(self):
        exe = sys.executable.replace("python.exe", "pythonw.exe") if os.name == "nt" else sys.executable
        subprocess.Popen([exe, os.path.join(HERE, "phd_launch.py")], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         **({"creationflags": 0x08000000} if os.name == "nt" else {}))

def handler(wz, static_dir):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def send(self, code, body, ctype="application/json"):
            b = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            for k, v in (("Content-Type", ctype), ("Content-Length", str(len(b))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                         ("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"), ("Referrer-Policy", "no-referrer")):
                self.send_header(k, v)
            self.end_headers(); self.wfile.write(b)
        def authed(self): return hmac.compare_digest(self.headers.get("X-PHD-Setup", ""), wz.token)
        def do_GET(self):
            p = self.path.split("?")[0]
            files = {"/": ("setup.html", "text/html; charset=utf-8"), "/setup.js": ("setup.js", "text/javascript"), "/setup.css": ("setup.css", "text/css")}
            if p in files: return self.send(200, open(os.path.join(static_dir, files[p][0]), "rb").read(), files[p][1])
            shared = {"/theme.css": ("theme.css", "text/css"), "/fonts/AtkinsonHyperlegibleNext.ttf": ("fonts/AtkinsonHyperlegibleNext.ttf", "font/ttf"),
                      "/fonts/Fraunces.ttf": ("fonts/Fraunces.ttf", "font/ttf"), "/fonts/JetBrainsMono.ttf": ("fonts/JetBrainsMono.ttf", "font/ttf")}
            if p in shared: return self.send(200, open(os.path.join(os.path.dirname(HERE), "web", "static", shared[p][0]), "rb").read(), shared[p][1])
            if not self.authed(): return self.send(403, {"error": "setup token required"})
            if p == "/api/state": return self.send(200, wz.state())
            return self.send(404, {"error": "not found"})
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); b = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
            if not self.authed(): return self.send(403, {"error": "setup token required"})
            p = self.path
            try:
                if p == "/api/operator": return self.send(200, wz.operator(b.get("accepted"), str(b.get("text", ""))))
                if not wz.accepted(): return self.send(403, {"error": "Tick the operator statement first."})
                if p == "/api/hardware": return self.send(200, wz.hardware())
                if p == "/api/download": return self.send(200, wz.start_downloads())
                if p == "/api/certs": return self.send(200, wz.certs())
                if p == "/api/elevate": return self.send(200, wz.elevate())
                if p == "/api/passphrase": return self.send(200, wz.passphrase(str(b.get("p", ""))))
                if p == "/api/startup": return self.send(200, wz.startup(bool(b.get("on"))))
                if p == "/api/finish": return self.send(200, wz.finish())
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(404, {"error": "not found"})
    return H

def serve(wz, port=0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler(wz, os.path.join(HERE, "setup_page")))
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/?t={wz.token}"

if __name__ == "__main__":
    import webbrowser
    data = os.environ.get("PHD_HOME") or os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PHD Gatlin")
    wz = Wizard(data); srv, url = serve(wz); print("PHD Gatlin setup:", url); webbrowser.open(url); srv.serve_forever()
