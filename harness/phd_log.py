"""PHD Gatlin logs and the "Save log for support" zip.

Rules (tested by tests/run_support_offline.py):
  - Rotating, size-capped files in <data>\\logs: setup, launcher, server, browser (and the model servers' own logs, filtered).
  - Every line: time with zone, app version, component, step, then facts. Never questions, answers, notes, documents,
    passphrases, cookies, tokens or keys. Callers only log steps and numbers; scrub() is the second line of defence.
  - The Windows user name in paths is replaced with <user>.
  - Nothing is sent anywhere. The support zip is a file the user chooses to send.
"""
import getpass, io, json, logging, logging.handlers, os, platform, re, subprocess, sys, time, zipfile

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_BYTES, BACKUPS = 512 * 1024, 3
COMPONENTS = ("setup", "launcher", "server", "browser")


def version():
    try:
        return open(os.path.join(APP, "VERSION")).read().strip()
    except OSError:
        return "unknown"


def data_dir():
    return os.environ.get("PHD_HOME") or os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PHD Gatlin")


def _user_names():
    names = set()
    for n in (os.environ.get("USERNAME"), os.environ.get("USER")):
        if n and len(n) > 1: names.add(n)
    try:
        n = getpass.getuser()
        if n and len(n) > 1: names.add(n)
    except Exception:
        pass
    home = os.path.basename(os.path.expanduser("~").rstrip("\\/"))
    if home and len(home) > 1 and home.lower() not in ("root", "home"): names.add(home)
    return sorted(names, key=len, reverse=True)


_SECRET = re.compile(r"(?i)\b(pass(?:phrase|word)?|p|cookie|set-cookie|token|secret|api[_-]?key|key|authorization|bearer|session|sid|phd)"
                     r"(\s*[\"']?\s*[:=]\s*[\"']?)([^\s\"'&,;}]{4,})")
_LONG_TOKEN = re.compile(r"\b[A-Za-z0-9_\-]{32,}\b")


def scrub(text):
    s = str(text)
    for n in _user_names():
        s = re.sub(r"(?i)(?<![A-Za-z0-9])" + re.escape(n) + r"(?![A-Za-z0-9])", "<user>", s)
    s = _SECRET.sub(lambda m: m.group(1) + m.group(2) + "<removed>", s)
    s = _LONG_TOKEN.sub(lambda m: m.group(0) if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", m.group(0)) else "<removed>", s)
    return s


class _Fmt(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(record.created))

    def format(self, record):
        record.version = version()
        return scrub(super().format(record))


def get(component, data=None):
    """A rotating logger for one component. Safe to call many times."""
    name = "phd." + component
    lg = logging.getLogger(name)
    want = os.path.join(data or data_dir(), "logs", component + ".log")
    if not any(getattr(h, "baseFilename", None) == os.path.abspath(want) for h in lg.handlers):
        for h in list(lg.handlers): lg.removeHandler(h); h.close()
        os.makedirs(os.path.dirname(want), exist_ok=True)
        h = logging.handlers.RotatingFileHandler(want, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
        h.setFormatter(_Fmt("%(asctime)s v%(version)s " + component + " %(levelname)s %(message)s"))
        lg.addHandler(h)
    lg.setLevel(logging.INFO); lg.propagate = False
    return lg


def step(lg, name, **facts):
    """Log one step with plain facts (numbers, names of steps, engine, error codes). Never pass user content."""
    lg.info("%s %s", name, json.dumps(facts, default=str, sort_keys=True))


def fail(lg, name, exc=None, **facts):
    lg.error("%s %s", name, json.dumps(facts, default=str, sort_keys=True), exc_info=exc if exc is not None else True)


# ------------------------------------------------------------------ model server logs: allow-list only
_MODEL_KEEP = re.compile(r"(?i)(error|warn|fail|abort|exception|load|ggml|llama_model|llama_context|vulkan|cuda|cpu|device|offload|"
                         r"backend|build|server is listening|listening|n_ctx|n_gpu|tokens per second|t/s|eval time|memory|vram|mib|gib)")
_MODEL_DROP = re.compile(r"(?i)(prompt|content|message|text|input|chat|user|assistant|system|token\s*=|\"|')")


def model_log_lines(path, keep=1500):
    try:
        raw = open(path, "rb").read()[-4_000_000:].decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    out = [l[:300] for l in raw if _MODEL_KEEP.search(l) and not _MODEL_DROP.search(l)]
    return out[-keep:]


_SETTINGS_KEEP = ("backend", "engine", "setup_complete", "app_version", "upgraded_from", "hardware_check", "engine_offer", "llama_tag", "url", "engine_result", "graphics_note", "graphics_crashed", "vulkan_device")

_WIN_FACTS = r"""$ErrorActionPreference='SilentlyContinue'
$g=@(Get-CimInstance Win32_VideoController | ForEach-Object { @{name=$_.Name; driver=$_.DriverVersion; date=[string]$_.DriverDate} })
$o=Get-CimInstance Win32_OperatingSystem; $c=@(Get-CimInstance Win32_Processor)[0].Name
$e=@(Get-WinEvent -MaxEvents 40 -FilterHashtable @{LogName='System'; Id=41,1001,4101,6008; StartTime=(Get-Date).AddDays(-14)} | Where-Object { $_.ProviderName -match 'Kernel-Power|WER-SystemErrorReporting|BugCheck|Display|EventLog' } | ForEach-Object { $code=''; if ($_.ProviderName -match 'WER-SystemErrorReporting|BugCheck' -and $_.Message -match '0x[0-9a-fA-F]{8}') { $code=$Matches[0] }; @{at=$_.TimeCreated.ToString('s'); id=$_.Id; source=$_.ProviderName; stop_code=$code} })
@{graphics=$g; processor=$c; memory_mb=[int]($o.TotalVisibleMemorySize/1024); free_memory_mb=[int]($o.FreePhysicalMemory/1024); crashes=$e} | ConvertTo-Json -Depth 4 -Compress"""

def windows_facts(run=subprocess.run):
    """Graphics cards, drivers, memory, and the time and code of recent Windows crashes or graphics driver resets. No event text."""
    if os.name != "nt" and run is subprocess.run: return None
    try:
        exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        return json.loads(run([exe, "-NoProfile", "-NonInteractive", "-Command", _WIN_FACTS], capture_output=True, text=True, timeout=40, creationflags=0x08000000).stdout)
    except Exception as e: return {"error": type(e).__name__}


def support_zip(data=None, extra=None):
    """Bytes of a zip for support. Contents are listed in README.txt inside it. Never: questions, answers, notes,
    documents, passphrase, cookies, tokens, keys, certificates, belts content."""
    data = data or data_dir()
    buf = io.BytesIO(); listed = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name, text):
            z.writestr(name, scrub(text)); listed.append(name)
        ldir = os.path.join(data, "logs")
        for f in sorted(os.listdir(ldir)) if os.path.isdir(ldir) else []:
            if re.fullmatch(r"(setup|launcher|server|browser)\.log(\.\d+)?", f):
                put("logs/" + f, open(os.path.join(ldir, f), encoding="utf-8", errors="replace").read())
        for f in sorted(os.listdir(data)) if os.path.isdir(data) else []:
            if re.fullmatch(r"[a-z]+-server\.log", f):
                put("model-logs/" + f, "\n".join(model_log_lines(os.path.join(data, f))) + "\n")
        try:
            cfg = json.load(open(os.path.join(data, "settings.json")))
            put("settings.json", json.dumps({k: cfg[k] for k in _SETTINGS_KEEP if k in cfg}, indent=1, default=str))
        except (OSError, ValueError):
            pass
        wf = windows_facts()
        if wf is not None: put("windows.json", json.dumps(wf, indent=1))
        bdir = os.path.join(data, "belts")
        belts = sorted(n for n in os.listdir(bdir) if os.path.isdir(os.path.join(bdir, n))) if os.path.isdir(bdir) else []
        put("about.json", json.dumps({"version": version(), "made": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "os": platform.platform(),
                                      "python": sys.version.split()[0], "belt_folders": belts, **(extra or {})}, indent=1, default=str))
        put("README.txt", "PHD Gatlin support log. Made on this PC by you; PHD Gatlin sent it nowhere.\n"
            "If your Desktop is kept in OneDrive or another cloud folder, this file is also in your own cloud storage. Delete it when you are done.\n"
                          "Included: " + ", ".join(listed) + "\n"
                          "Never included: your questions and answers, notes, documents, passphrase, cookies, tokens, keys, certificates, belt contents.\n"
                          "Your Windows user name is replaced with <user>.\n")
    return buf.getvalue()


def desktop_dir():
    if os.name == "nt":
        try:
            import ctypes
            b = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, b) == 0 and b.value: return b.value
        except Exception: pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def save_support_zip(data=None, folder=None, extra=None):
    blob = support_zip(data, extra)
    folder = folder or desktop_dir()
    if not os.path.isdir(folder): folder = data or data_dir()
    path = os.path.join(folder, time.strftime("PHD-Gatlin-support-%Y%m%d-%H%M%S.zip"))
    open(path, "wb").write(blob)
    return path
