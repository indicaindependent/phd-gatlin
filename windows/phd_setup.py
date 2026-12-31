"""PHD Gatlin one-PC setup core (Windows edition). Used by the setup wizard page and by the one elevated step.

Steps, each safe to re-run:
  hardware()        what this PC has, and which model backend it will use (said plainly, never guessed)
  download(...)     resumable download, SHA-256 checked before the file is kept
  make_ca(...)      a local root limited to home.arpa names (critical nameConstraints, same rule as Pin 0)
                    and a leaf certificate for phd.home.arpa
  hosts_add/remove  one marked block in the hosts file, with a one-time backup
  admin_apply(...)  the ONE elevated step: trust the root (certutil), add the hosts line, Firefox enterprise roots
Nothing here sends data anywhere except the pinned downloads in components.json.
"""
import datetime, hashlib, http.client, json, time, os, platform, re, secrets, shutil, subprocess, sys, urllib.request, threading

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "phd.home.arpa"
BEGIN, END = "# PHD Gatlin BEGIN (managed; remove with the uninstaller)", "# PHD Gatlin END"
MIN_VRAM_MIB = 11776           # a "12 GB" card reports a little under 12,288 MiB (an RTX 5070 reports 12,227); the model used 9,940-9,990 MiB on it
MIN_RAM_MIB = 15 * 1024       # a "16 GB" PC reports about 15.6-15.9 GB after hardware reservations (measured 15,982 MiB on a 16 GB CI runner)
MODEL_DISK_MIB = 14 * 1024

class SetupError(Exception):
    pass

# ---------------------------------------------------------------- hardware
def _nvidia(run=subprocess.run):
    try:
        out = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    gpus = []
    for line in out.strip().splitlines():
        m = re.match(r"\s*(.+?),\s*(\d+)\s*$", line)
        if m: gpus.append({"name": m.group(1), "vram_mib": int(m.group(2))})
    return gpus

def _ram_mib():
    if os.name == "nt":
        import ctypes
        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        s = MS(); s.dwLength = ctypes.sizeof(MS); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)); return s.ullTotalPhys // 1048576
    try:
        return int(re.search(r"MemTotal:\s+(\d+)", open("/proc/meminfo").read()).group(1)) // 1024
    except (OSError, AttributeError):
        return 0

def hardware(install_dir=None, run=subprocess.run, ram_mib=None, free_mib=None):
    gpus = _nvidia(run)
    ram = _ram_mib() if ram_mib is None else ram_mib
    free = (shutil.disk_usage(install_dir or HERE).free // 1048576) if free_mib is None else free_mib
    best = max(gpus, key=lambda g: g["vram_mib"]) if gpus else None
    try_vulkan = not gpus   # no NVIDIA card: Intel or AMD graphics may run the model through Vulkan; measured later, never guessed from a name
    if best and best["vram_mib"] >= MIN_VRAM_MIB:
        backend, verdict = "cuda", f"Fast: your {best['name']} ({round(best['vram_mib'] / 1024)} GB) runs the model on the graphics card."
    elif best:
        backend, verdict = "cpu", (f"Your {best['name']} has {round(best['vram_mib'] / 1024)} GB; the model needs about 12 GB on the card, so it will run on the processor instead. "
                                   "That works, but answers will be much slower (we have not measured how much slower yet).")
    else:
        backend, verdict = "cpu", ("No NVIDIA graphics card found, so the model runs on the processor for now. That works, but answers are slower. "
                                   "PHD Gatlin can test your graphics (Intel or AMD) and switch to it if it is measurably faster.")
    if ram and ram < 23 * 1024: verdict += f" This PC has about {round(ram / 1024)} GB of memory and the model needs about 12 GB of it, so Windows may feel slow while PHD Gatlin is open. Close other programs first, and quit PHD Gatlin when you're done."
    problems = []
    if ram and ram < MIN_RAM_MIB: problems.append(f"This PC has {ram // 1024} GB of memory; 16 GB or more is needed.")
    if free < MODEL_DISK_MIB: problems.append(f"About 14 GB of free disk space is needed; {free // 1024} GB is free.")
    return {"os": platform.platform(), "gpus": gpus, "try_vulkan": try_vulkan, "ram_mib": ram, "free_mib": free, "backend": backend, "verdict": verdict, "problems": problems, "ok": not problems}

# ---------------------------------------------------------------- engines (each in its own folder: the zips share file names)
DEVICE_LINE = re.compile(r"^\s*((?:Vulkan|CUDA|SYCL|Metal)\d+):\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)\s*$")
def list_devices(llama_dir, run=subprocess.run):
    """The engine's own device list (llama-server --list-devices). Returns [{id, name, total_mib, free_mib}]."""
    exe = os.path.join(llama_dir, "llama-server" + (".exe" if os.name == "nt" else ""))
    try:
        r = run([exe, "--list-devices"], capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SetupError(f"the graphics engine did not run: {type(e).__name__}")
    out = []
    for line in (r.stdout or "").splitlines() + (r.stderr or "").splitlines():
        m = DEVICE_LINE.match(line)
        if m: out.append({"id": m.group(1), "name": m.group(2), "total_mib": int(m.group(3)), "free_mib": int(m.group(4))})
    return out
def graphics_kind(name):
    """'card' = its own memory; 'shared' = built into the processor and borrowing the PC's memory. Unknown names count as shared, the careful answer."""
    n = re.sub(r"\((?:TM|R)\)", "", str(name or ""), flags=re.I)
    if re.search(r"NVIDIA|GeForce|Quadro|\bRTX\b", n, re.I): return "card"
    if re.search(r"Vega\s*\d{1,2}\s+(Mobile\s+)?Graphics", n, re.I): return "shared"   # Ryzen "RX Vega 11 Graphics"
    if re.search(r"Radeon\s+(RX|Pro\s+(W|V|VII|Duo)|VII|AI\s+Pro)", n, re.I): return "shared" if re.search(r"\bRX\s+Vega\s+\d{1,2}\s*$", n, re.I) and not re.search(r"(56|64)\s*$", n) else "card"
    if re.search(r"\bArc\b.*\b(Pro\s+)?[AB]\d{2,3}\b", n, re.I): return "card"
    return "shared"

SHARED_MIN_RAM_MIB = 30 * 1024   # built-in graphics borrow about 12 GB of the PC's own memory; below a "32 GB" PC that starves Windows
def pick_graphics(devs, ram_mib):
    """A real card always wins over graphics built into the processor, however much shared memory those report.
    Returns (device or None, plain reason)."""
    cards = [d for d in devs if graphics_kind(d["name"]) == "card"]; pool = cards or devs
    best = max(pool, key=lambda d: d["free_mib"])
    if best["free_mib"] < MIN_VRAM_MIB:
        return None, f"Your graphics ({best['name']}) can use about {best['free_mib'] // 1024} GB of memory; the model needs about 12 GB there, so PHD Gatlin stays on the processor."
    if not cards and ram_mib and ram_mib < SHARED_MIN_RAM_MIB:
        return None, "Your graphics are built into the processor and share the PC's memory. The model would take about 12 GB of it and could slow down or freeze Windows, so PHD Gatlin stays on the processor."
    return best, ""

def engine_dir(data, engine):
    return os.path.join(data, "engines", engine)
def install_engine(data, comp, engine, progress=None, opener=None):
    """Download one pinned llama.cpp build and unpack it, flat, into its own folder."""
    import zipfile
    f = comp["llama_cpp"]["files"][engine]
    ddir = os.path.join(data, "downloads"); os.makedirs(ddir, exist_ok=True)
    z = download(f["url"], os.path.join(ddir, f["name"]), f["sha256"], f.get("size"), progress=progress, opener=opener)
    target = engine_dir(data, engine); os.makedirs(target, exist_ok=True)
    with zipfile.ZipFile(z) as zz:
        for n in zz.namelist():
            if n.endswith("/"): continue
            base = os.path.basename(n)
            if not re.fullmatch(r"[A-Za-z0-9._-]+", base): continue
            with zz.open(n) as src, open(os.path.join(target, base), "wb") as out: shutil.copyfileobj(src, out)
    return target

# ---------------------------------------------------------------- downloads
def download(url, dest, sha256, size=None, progress=None, chunk=1 << 20, opener=None, tries=5, pause=3):
    """_download_once with retries: a busy server (429/5xx) or a dropped connection is retried, resuming where it stopped."""
    for i in range(tries):
        try:
            return _download_once(url, dest, sha256, size, progress, chunk, opener)
        except (OSError, http.client.HTTPException) as e:
            code = getattr(e, "code", None)
            if i == tries - 1 or (code is not None and code < 500 and code != 429): raise
            time.sleep(pause * (i + 1))

def _download_once(url, dest, sha256, size, progress, chunk, opener):
    """Resumable: keeps dest + '.part' and continues with an HTTP Range request. The file is only renamed into place
    after its SHA-256 matches. A mismatch deletes the partial file and raises."""
    if os.path.exists(dest) and _sha_file(dest) == sha256: return dest
    if not url.startswith("https://"): raise SetupError("refusing a non-HTTPS download")
    part = dest + ".part"; have = os.path.getsize(part) if os.path.exists(part) else 0
    if size and have > size: os.remove(part); have = 0
    req = urllib.request.Request(url, headers={"User-Agent": "PHD-Gatlin-setup", **({"Range": f"bytes={have}-"} if have else {})})
    op = opener or urllib.request.build_opener()
    with op.open(req, timeout=60) as r:
        if have and r.status != 206: have = 0          # server ignored Range: start over
        with open(part, "ab" if have else "wb") as f:
            done = have
            while True:
                b = r.read(chunk)
                if not b: break
                f.write(b); done += len(b)
                if progress: progress(done, size)
    if _sha_file(part) != sha256:
        os.remove(part); raise SetupError(f"{os.path.basename(dest)}: the download does not match its pinned SHA-256, so it was deleted. Try again.")
    os.replace(part, dest); return dest

def _sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

# ---------------------------------------------------------------- local certificates (home.arpa only)
def make_ca(folder, now=None):
    """Creates root.crt/root.key (once) and a fresh phd.home.arpa leaf. The root can only vouch for phd.home.arpa itself
    and never for any IP address (critical nameConstraints). Narrower than Pin 0's home.arpa on purpose (security grade M2):
    the root key is a user-readable file, so it must not be able to mint certificates for pin0.home.arpa on the same PC."""
    from cryptography import x509
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    import ipaddress
    os.makedirs(folder, exist_ok=True)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    rk, rc = os.path.join(folder, "root.key"), os.path.join(folder, "root.crt")
    if os.path.exists(rc):
        try: check_root(rc, now=now)
        except SetupError: os.remove(rc)            # an older or broader root (e.g. a pre-M2 build) is replaced, never reused
    if not os.path.exists(rc):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, ROOT_CN)])
        nc = x509.NameConstraints(permitted_subtrees=[x509.DNSName(NAME)],
                                  excluded_subtrees=[x509.IPAddress(ipaddress.ip_network("0.0.0.0/0")), x509.IPAddress(ipaddress.ip_network("::/0"))])
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=3650))
                .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False,
                                             key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
                .add_extension(nc, critical=True)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                .sign(key, hashes.SHA256()))
        _write_secret(rk, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        open(rc, "wb").write(cert.public_bytes(serialization.Encoding.PEM))
    rkey = serialization.load_pem_private_key(open(rk, "rb").read(), None); rcert = x509.load_pem_x509_certificate(open(rc, "rb").read())
    lkey = ec.generate_private_key(ec.SECP256R1())
    leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, NAME)])).issuer_name(rcert.subject)
            .public_key(lkey.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=397))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(NAME)]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(rkey.public_key()), critical=False)
            .sign(rkey, hashes.SHA256()))
    _write_secret(os.path.join(folder, "leaf.key"), lkey.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    open(os.path.join(folder, "leaf.crt"), "wb").write(leaf.public_bytes(serialization.Encoding.PEM))
    fp = rcert.fingerprint(hashes.SHA256()).hex().upper()
    return {"root": rc, "leaf": os.path.join(folder, "leaf.crt"), "key": os.path.join(folder, "leaf.key"), "root_sha256": fp, "leaf_expires": leaf.not_valid_after_utc.date().isoformat()}

ROOT_CN = "PHD Gatlin Local Root (phd.home.arpa only)"

def check_root(path, now=None):
    """Security grade M1: the elevated step trusts root.crt machine-wide, and that file sits in a folder any program
    running as this user can write. So before certutil runs, the certificate must be exactly what make_ca() makes:
    self-signed, CN = ROOT_CN, CA with pathlen 0, critical nameConstraints permitting ONLY phd.home.arpa and excluding
    every IP address, and a sane validity window. Anything else is refused."""
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric import ec
    import ipaddress
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try: c = x509.load_pem_x509_certificate(path if isinstance(path, bytes) else open(path, "rb").read())
    except (OSError, ValueError) as e: raise SetupError(f"local certificate unreadable: {e}")
    cn = [a.value for a in c.subject.get_attributes_for_oid(x509.oid.NameOID.COMMON_NAME)]
    if c.subject != c.issuer or cn != [ROOT_CN]: raise SetupError("local certificate has an unexpected name")
    try:
        bc = c.extensions.get_extension_for_class(x509.BasicConstraints); nce = c.extensions.get_extension_for_class(x509.NameConstraints)
    except x509.ExtensionNotFound: raise SetupError("local certificate is missing its limits")
    if not (bc.critical and bc.value.ca and bc.value.path_length == 0): raise SetupError("local certificate is not a pathlen-0 CA")
    want_ex = {ipaddress.ip_network("0.0.0.0/0"), ipaddress.ip_network("::/0")}
    if not nce.critical or list(nce.value.permitted_subtrees or []) != [x509.DNSName(NAME)] \
            or {g.value for g in (nce.value.excluded_subtrees or []) if isinstance(g, x509.IPAddress)} != want_ex or len(nce.value.excluded_subtrees or []) != 2:
        raise SetupError("local certificate is not limited to phd.home.arpa")
    nb, na = c.not_valid_before_utc, c.not_valid_after_utc
    if nb > now + datetime.timedelta(hours=1) or na <= now or na - nb > datetime.timedelta(days=3651):
        raise SetupError("local certificate has an unexpected validity window")
    pk = c.public_key()
    if not isinstance(pk, ec.EllipticCurvePublicKey): raise SetupError("local certificate has an unexpected key type")
    try: pk.verify(c.signature, c.tbs_certificate_bytes, ec.ECDSA(c.signature_hash_algorithm))
    except Exception: raise SetupError("local certificate is not self-signed")
    return c

def leaf_needs_renewal(folder, days=30, now=None):
    from cryptography import x509
    try: c = x509.load_pem_x509_certificate(open(os.path.join(folder, "leaf.crt"), "rb").read())
    except OSError: return True
    return c.not_valid_after_utc - (now or datetime.datetime.now(datetime.timezone.utc)) < datetime.timedelta(days=days)

def _write_secret(path, data):
    with open(path, "wb") as f: f.write(data)
    try: os.chmod(path, 0o600)
    except OSError: pass

# ---------------------------------------------------------------- saving files safely
def _access(path):
    """A file's Windows permission list as text (SDDL), or None if it can't be read."""
    import ctypes
    from ctypes import wintypes as w
    a = ctypes.WinDLL("advapi32", use_last_error=True); k = ctypes.WinDLL("kernel32"); DACL = 4
    a.GetFileSecurityW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]; a.GetFileSecurityW.restype = w.BOOL
    conv = a.ConvertSecurityDescriptorToStringSecurityDescriptorW
    conv.argtypes = [ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]; conv.restype = w.BOOL
    k.LocalFree.argtypes = [ctypes.c_void_p]; k.LocalFree.restype = ctypes.c_void_p
    n = w.DWORD(0); a.GetFileSecurityW(path, DACL, None, 0, ctypes.byref(n))
    if not n.value: return None
    sd = ctypes.create_string_buffer(n.value); out = ctypes.c_void_p()
    if not a.GetFileSecurityW(path, DACL, sd, n, ctypes.byref(n)) or not conv(sd, 1, DACL, ctypes.byref(out), None): return None
    try: return ctypes.wstring_at(out.value)
    finally: k.LocalFree(out)

def _same_access(a, b):
    """True when two permission lists are the same, inherited marks included. AI and AR are bookkeeping flags, not permissions."""
    def norm(s):
        flags, sep, rest = s.partition("(")
        return flags.replace("AI", "").replace("AR", ""), sep + rest
    return bool(a) and bool(b) and norm(a) == norm(b)

def _swap(tmp, path):
    """Put tmp in path's place in one step, keeping the old file's permissions. On Windows the copy beside it normally
    inherits the same ones, so a plain swap keeps them inherited. If the old file has its own, ReplaceFileW carries them over."""
    if os.name == "nt" and os.path.exists(path) and not _same_access(_access(path), _access(tmp)):
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True); f = k.ReplaceFileW
        f.argtypes = [ctypes.c_wchar_p] * 3 + [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]; f.restype = ctypes.c_int
        if not f(path, tmp, None, 0, None, None): raise ctypes.WinError(ctypes.get_last_error())
    else:
        if os.name != "nt" and os.path.exists(path): shutil.copymode(path, tmp)
        os.replace(tmp, path)

def safe_write(path, data, swap=_swap, tries=5, wait=0.1):
    """Save bytes by writing a copy beside the file, then swapping it in, so a crash leaves the old file or the new one.
    If something won't allow the swap, write in place, check it, and put the old bytes back if that fails. The in-place
    way does not have the same protection against a crash or power cut."""
    path = os.path.realpath(path); tmp = f"{path}.phd-new-{secrets.token_hex(8)}"
    try: old = open(path, "rb").read()
    except FileNotFoundError: old = None
    if old == data: return path
    try:
        with open(tmp, "xb") as f: f.write(data); f.flush(); os.fsync(f.fileno())   # x: a new file, never one (or a link) already there
        for n in range(tries):
            try: swap(tmp, path); break
            except OSError:   # another program may have the file open for a moment
                if n == tries - 1: raise
                time.sleep(wait)
        if open(path, "rb").read() == data: return path
        raise OSError("the saved file did not read back as written")
    except OSError:
        try:
            with open(path, "wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
            if open(path, "rb").read() != data: raise OSError("the saved file did not read back as written")
        except OSError:
            if old is not None:
                try:
                    if open(path, "rb").read() != old:
                        with open(path, "wb") as f: f.write(old)
                except OSError: pass
            raise
        return path
    finally:
        try: os.remove(tmp)
        except OSError: pass

def load_json(path):
    """A saved dict, or {} when there is none. A file that is being swapped at this moment is tried again, not read as empty."""
    for n in range(5):
        try: return json.loads(open(path, "rb").read().decode("utf-8"))
        except FileNotFoundError:
            if n: return {}
        except PermissionError: pass
        except (OSError, ValueError): return {}
        time.sleep(0.05)
    return {}

def save_json(path, obj, indent=1):
    return safe_write(path, json.dumps(obj, indent=indent).encode("utf-8"))

# ---------------------------------------------------------------- Windows folders and tools, for the administrator step
KNOWN = {"ProgramFiles": "905e63b6-c1bf-494e-b29c-65b732d3d21a", "ProgramFiles(x86)": "7c5a40ef-a0fb-4bfc-874a-c0f2e0b9fa8e",
         "ProgramData": "62ab5d82-fdc1-4dc3-a9dd-070d1d495d97", "System": "1ac14e77-02e7-4e5d-b744-2eb1ae5198b7"}
def known_folder(name):
    """A Windows folder, asked from Windows itself: the environment can be changed by the user, and this is used as administrator."""
    if os.name != "nt": return os.environ.get(name)
    import ctypes, uuid
    f = ctypes.WinDLL("shell32").SHGetKnownFolderPath; free = ctypes.WinDLL("ole32").CoTaskMemFree
    f.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]; f.restype = ctypes.c_long
    free.argtypes = [ctypes.c_void_p]; free.restype = None; out = ctypes.c_void_p()
    try:
        if f(uuid.UUID(KNOWN[name]).bytes_le, 0, None, ctypes.byref(out)) != 0: raise OSError(f"Windows did not say where {name} is")
        return ctypes.wstring_at(out.value)
    finally: free(out)

def system_run(args, **kw):
    """Run one of Windows' own tools (certutil, icacls, reg) from System32 by its full path, so a program with the same name
    in the current folder or on the user's PATH is never started as administrator."""
    if os.name == "nt": d = known_folder("System"); args = [os.path.join(d, args[0] + ".exe"), *args[1:]]; kw.setdefault("cwd", d)
    return subprocess.run(args, **kw)

# ---------------------------------------------------------------- hosts file
def hosts_path():
    return os.path.join(known_folder("System"), "drivers", "etc", "hosts") if os.name == "nt" else "/etc/hosts"

def _read_hosts(path):
    """Every byte is kept as it is (latin-1 maps each byte to one character), so comments in any language survive."""
    with open(path, encoding="latin-1", newline="") as f: return f.read()

def _write_hosts(path, text): safe_write(path, text.encode("latin-1"))

def _change_hosts(path, change):
    """Read, change and save the hosts file. If another program edits it in between, start again from its version."""
    for _ in range(5):
        text = _read_hosts(path) if os.path.exists(path) else ""; new = change(text)
        if (_read_hosts(path) if os.path.exists(path) else "") == text: _write_hosts(path, new); return path
    raise OSError("another program keeps changing the hosts file")

def hosts_repair(path=None):
    """0.2.0 to 0.4.0 could replace letters such as accents in the hosts file with a placeholder. Put those lines back
    from the backup made before the first change; every other line, and any later edit, is left alone."""
    path = path or hosts_path(); bak = path + ".phd-backup"
    if not (os.path.exists(path) and os.path.exists(bak)): return 0
    bad = b"\xef\xbf\xbd"; cur = open(path, "rb").read(); old = open(bak, "rb").read()
    if bad not in cur or bad in old: return 0
    want = {}
    for l in old.splitlines(): want.setdefault(l.decode("utf-8", "replace").encode("utf-8"), l)
    out, n = [], 0
    for l in cur.splitlines(keepends=True):
        body = l.rstrip(b"\r\n"); good = want.get(body) if bad in body else None
        if good is not None: l = good + l[len(body):]; n += 1
        out.append(l)
    if n:
        safe_write(path, b"".join(out))
    return n

def _strip_block(text):
    return re.sub(r"\r?\n?" + re.escape(BEGIN) + r".*?" + re.escape(END) + r"\r?\n?", "\n", text, flags=re.S)

def hosts_add(path=None, name=NAME, ip="127.0.0.1"):
    path = path or hosts_path(); bak = path + ".phd-backup"
    if not os.path.exists(bak): safe_write(bak, open(path, "rb").read() if os.path.exists(path) else b"")
    def add(text):
        nl = "\r\n" if "\r\n" in text or os.name == "nt" else "\n"; body = _strip_block(text).rstrip("\r\n")
        return (body + nl if body else "") + BEGIN + nl + f"{ip} {name}" + nl + END + nl
    return _change_hosts(path, add)

def hosts_remove(path=None):
    path = path or hosts_path()
    if not os.path.exists(path): return path
    hosts_repair(path)
    return _change_hosts(path, lambda text: _strip_block(text).rstrip("\r\n") + ("\r\n" if "\r\n" in text else "\n") if BEGIN in text else text)

# ---------------------------------------------------------------- the one elevated step (Windows)
FIREFOX_POLICY = {"policies": {"Certificates": {"ImportEnterpriseRoots": True}}}

def _policies(f):
    """Firefox's policies.json as a dict, {} when there is none, None when it can't be read."""
    if not os.path.exists(f): return {}
    try: d = json.loads(open(f, "rb").read().decode("utf-8-sig"))
    except (OSError, ValueError): return None
    return d if isinstance(d, dict) and isinstance(d.get("policies", {}), dict) and isinstance(d.get("policies", {}).get("Certificates", {}), dict) else None

def firefox_policy(ff_dir):
    """Merge ImportEnterpriseRoots into Firefox's policies.json so Firefox trusts the Windows store (it keeps its own)."""
    d = os.path.join(ff_dir, "distribution"); os.makedirs(d, exist_ok=True); f = os.path.join(d, "policies.json")
    cur = _policies(f)
    if cur is None: return None   # there is a file, but it isn't one we can read: it belongs to someone else, so leave it
    cur.setdefault("policies", {}).setdefault("Certificates", {})["ImportEnterpriseRoots"] = True
    save_json(f, cur, 2); return f

# Exit codes of the elevated step. Only a number crosses back, so the elevated process never writes into the user's folders.
ADMIN_ERRORS = {20: "The certificate made in this step could not be read or did not pass its check. Press the button to make a new one.",
                21: "Windows would not let the admin step create its protected folder in ProgramData.",
                22: "Windows did not accept the local certificate. On a work or school PC, its administrator may block this.",
                23: "Windows blocked the change to its hosts file, so the address could not be added. Security software often protects that file; check its history for a blocked change. Please don't turn it off. The file can also be marked read-only.",
                24: "The address and certificate are in place, but the Firefox setting could not be saved. Close Firefox and try again."}

def admin_apply(cert_dir, **kw):
    stage = [1]
    try: return _admin_apply(stage, cert_dir, **kw)
    except Exception as e: e.phd_stage = stage[0]; raise

def _admin_apply(stage, cert_dir, run=system_run, hosts=None, ff_dirs=None, trust_dir=None):
    if os.name != "nt" and run is system_run: raise SetupError("admin_apply runs on Windows")
    # M1 and its follow-up: read the bytes ONCE, check those bytes, copy them into an admin-only folder, and hand certutil
    # that copy, so nothing running as the user can swap root.crt between the check and the trust.
    stage[0] = 20
    raw = open(os.path.join(cert_dir, "root.crt"), "rb").read()
    check_root(raw)
    stage[0] = 21
    # Any program can make folders in ProgramData, so one with a known name could be a link, or belong to someone else.
    # Make a new one each time (mkdir fails if the name is taken) and remove it again afterwards.
    tdir = trust_dir or os.path.join(known_folder("ProgramData"), "PHD Gatlin-" + secrets.token_hex(8))
    os.mkdir(tdir, 0o700)
    try:
        a = run(["icacls", tdir, "/inheritance:r", "/grant:r", "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F"], capture_output=True, text=True)
        if a.returncode != 0: raise SetupError("could not lock the certificate folder to administrators")
        trusted = os.path.join(tdir, "root-trusted.crt")
        with open(trusted, "xb") as f: f.write(raw)
        stage[0] = 22
        r = run(["certutil", "-addstore", "-f", "Root", trusted], capture_output=True, text=True)
        if r.returncode != 0: raise SetupError("Windows did not accept the local certificate: " + (r.stdout or r.stderr)[-200:])
    finally: shutil.rmtree(tdir, ignore_errors=True)
    stage[0] = 23
    hosts_add(hosts)
    stage[0] = 24
    firefox_trust(run=run, ff_dirs=ff_dirs)
    return True
# ---------------------------------------------------------------- Firefox
# Firefox keeps its own certificate list. It trusts the Windows store only with the ImportEnterpriseRoots policy, and it
# reads policies ONLY when it starts. Setting the policy in the registry covers every Firefox on the PC (per-machine,
# per-user and Store installs). policies.json is also written, but only for Firefox under Program Files: this code runs as
# administrator, and in a folder the user can write, any program could plant a link that sends the write somewhere else.
# We never overwrite a policy someone else set: a marker records what we added, and uninstall removes only that.
FF_POLICY_KEY = r"HKLM\SOFTWARE\Policies\Mozilla\Firefox\Certificates"
MARK_KEY = r"HKLM\SOFTWARE\Indica Independent Media\PHD Gatlin"
def _reg_query(run, key, name):
    r = run(["reg", "query", key, "/v", name], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None
def program_files():
    return [d for d in (known_folder("ProgramFiles"), known_folder("ProgramFiles(x86)")) if d]

def _inside(d, roots):
    """True when d, with every link followed, is a folder below one of roots."""
    real = os.path.normcase(os.path.realpath(d))
    return any(real.startswith(os.path.normcase(os.path.realpath(r)).rstrip("\\/") + os.sep) for r in roots)

def firefox_dirs(run=system_run):
    """Firefox folders the administrator step may write to: the machine's own list and the usual places, and only under
    Program Files. A Firefox anywhere else (per user, another drive) is covered by the registry policy."""
    found, roots = [], program_files()
    for key in (r"HKLM\SOFTWARE\Mozilla\Mozilla Firefox", r"HKLM\SOFTWARE\WOW6432Node\Mozilla\Mozilla Firefox"):
        r = run(["reg", "query", key, "/s", "/v", "Install Directory"], capture_output=True, text=True)
        for line in (r.stdout or "").splitlines() if r.returncode == 0 else []:
            m = re.match(r"\s*Install Directory\s+REG_SZ\s+(.+?)\s*$", line)
            if m: found.append(m.group(1))
    found += [os.path.join(d, "Mozilla Firefox") for d in roots]
    out = []
    for d in map(os.path.realpath, found):   # the real folder, so a link can't be changed after the check
        if os.path.isdir(d) and _inside(d, roots) and os.path.normcase(d) not in [os.path.normcase(x) for x in out]: out.append(d)
    return out
def root_trusted(run=system_run):
    """True when setup has put our certificate in the Windows store. Without it there is nothing for Firefox to trust, so its setting is left alone."""
    try: return ROOT_CN in (run(["certutil", "-store", "Root", ROOT_CN], capture_output=True, text=True).stdout or "")
    except OSError: return False

def firefox_trust(run=system_run, ff_dirs=None):
    if os.name == "nt" or run is not system_run:
        if _reg_query(run, FF_POLICY_KEY, "ImportEnterpriseRoots") is None:
            run(["reg", "add", FF_POLICY_KEY, "/v", "ImportEnterpriseRoots", "/t", "REG_DWORD", "/d", "1", "/f"], capture_output=True, text=True)
            run(["reg", "add", MARK_KEY, "/v", "firefox_policy_added", "/t", "REG_DWORD", "/d", "1", "/f"], capture_output=True, text=True)
    done = []
    for ff in ff_dirs if ff_dirs is not None else firefox_dirs(run):
        if ff and os.path.isdir(ff):
            f = os.path.join(ff, "distribution", "policies.json")
            had = ((_policies(f) or {}).get("policies", {}).get("Certificates", {}).get("ImportEnterpriseRoots") is not None)
            if firefox_policy(ff) is None: continue   # the registry setting above still covers this Firefox
            if not had: open(os.path.join(ff, "distribution", "phd-gatlin-added.txt"), "w").write("PHD Gatlin added ImportEnterpriseRoots to policies.json; its uninstaller removes it.\n")
            done.append(ff)
    return done
def firefox_untrust(run=system_run, ff_dirs=None):
    if _reg_query(run, MARK_KEY, "firefox_policy_added") is not None:
        run(["reg", "delete", FF_POLICY_KEY, "/v", "ImportEnterpriseRoots", "/f"], capture_output=True, text=True)
        run(["reg", "delete", MARK_KEY, "/v", "firefox_policy_added", "/f"], capture_output=True, text=True)
    for ff in ff_dirs if ff_dirs is not None else firefox_dirs(run):
        mark = os.path.join(ff, "distribution", "phd-gatlin-added.txt"); f = os.path.join(ff, "distribution", "policies.json")
        if not os.path.exists(mark): continue
        try:
            cur = json.load(open(f)); cur.get("policies", {}).get("Certificates", {}).pop("ImportEnterpriseRoots", None)
            if not cur.get("policies", {}).get("Certificates"): cur.get("policies", {}).pop("Certificates", None)
            if cur.get("policies"): save_json(f, cur, 2)
            else: os.remove(f)
        except (OSError, ValueError):
            pass
        os.remove(mark)
def _remove_old_copy():
    """0.4.2 and older left their copy of the certificate in ProgramData\\PHD Gatlin. Remove it, unless that folder is a link."""
    try:
        base = known_folder("ProgramData"); d = os.path.join(base, "PHD Gatlin")
        if os.path.normcase(os.path.realpath(d)) == os.path.normcase(os.path.join(os.path.realpath(base), "PHD Gatlin")): os.remove(os.path.join(d, "root-trusted.crt")); os.rmdir(d)
    except (OSError, TypeError): pass

def admin_remove_all(run=system_run, hosts=None, ff_dirs=None):
    """Uninstall (runs as the installer, not as the user): remove the trusted root by its name, the hosts line and the
    Firefox setting we added. The user's data folder is kept."""
    run(["certutil", "-delstore", "Root", ROOT_CN], capture_output=True, text=True)
    hosts_remove(hosts)
    _remove_old_copy()
    firefox_untrust(run=run, ff_dirs=ff_dirs)

def root_thumbprint(cert_dir):
    """certutil identifies a certificate by its SHA-1 thumbprint (the Windows 'cert hash'), not SHA-256."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    c = x509.load_pem_x509_certificate(open(os.path.join(cert_dir, "root.crt"), "rb").read())
    return c.fingerprint(hashes.SHA1()).hex()

def admin_remove(thumbprint, run=system_run, hosts=None):
    if not re.fullmatch(r"[0-9a-fA-F]{40}", thumbprint or ""): raise SetupError("expected a 40-character certificate thumbprint")
    run(["certutil", "-delstore", "Root", thumbprint], capture_output=True, text=True)
    hosts_remove(hosts)
    try: firefox_untrust(run=run)
    except Exception: pass
    _remove_old_copy()

def admin_remove_local(cert_dir, run=system_run, hosts=None):
    """The Start menu's "remove address and certificate", as administrator. root.crt is in the user's folder, so another program
    could have swapped it: its thumbprint is used only when it passes the same check as setup. Otherwise remove ours by name."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    try: raw = open(os.path.join(cert_dir, "root.crt"), "rb").read(); check_root(raw); thumb = x509.load_pem_x509_certificate(raw).fingerprint(hashes.SHA1()).hex()
    except (OSError, SetupError): thumb = None
    if thumb: admin_remove(thumb, run=run, hosts=hosts)
    else: admin_remove_all(run=run, hosts=hosts)

def data_dir():
    return os.environ.get("PHD_HOME") or os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PHD Gatlin")

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "hardware": print(json.dumps(hardware(), indent=1))
    elif len(sys.argv) > 2 and sys.argv[1] == "admin-apply":
        try: admin_apply(sys.argv[2]); print("ok")
        except Exception as e: print(f"{type(e).__name__}: {e}", file=sys.stderr); sys.exit(getattr(e, "phd_stage", 1))
    elif len(sys.argv) > 2 and sys.argv[1] == "admin-remove": admin_remove(sys.argv[2]); print("ok")
    elif len(sys.argv) > 1 and sys.argv[1] == "admin-remove-all": admin_remove_all(); print("ok")
    elif len(sys.argv) > 1 and sys.argv[1] == "firefox-trust":   # installer, every install and upgrade: only where setup already added our certificate
        try: hosts_repair()   # undo damage an older version may have done; never blocks the install
        except OSError: pass
        if root_trusted(): firefox_trust()
        print("ok")
    elif len(sys.argv) > 1 and sys.argv[1] == "admin-remove-local":
        admin_remove_local(os.path.join(data_dir(), "certs"))
        print("ok")
    else: sys.exit("usage: phd_setup.py hardware | admin-apply <cert dir> | admin-remove <sha1 thumbprint> | admin-remove-local")
