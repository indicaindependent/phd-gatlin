"""PHD Gatlin automatic belt refresh (SMART TTL): when PHD Gatlin opens and the PC is online, fetch the published
belt index, and install any newer belt that passes every check. Offline, it does nothing and the expiry warnings
carry the message. A failed or unverifiable update is skipped with a notice; the current belt keeps working.

Checks, in order: HTTPS only; the index is signed with the publisher's Ed25519 key (pinned in this file or by
PHD_UPDATE_PUBKEY, hex); each belt archive's SHA-256 matches the signed index; the zip holds only plain files with
safe names inside one folder, within size limits; the unpacked belt loads (every cartridge hash matches belt.json).
Only then is it swapped in. The old belt is archived (last 3 kept) for rollback, never deleted.

Index format (belts-index.json, plus belts-index.json.sig = raw 64-byte Ed25519 signature over the exact bytes):
  {"format": "phd-belts-index/1", "published_at": "...Z", "belts": [{"belt_id", "version", "url", "sha256"}]}
"""
import datetime, io, json, os, re, shutil, ssl, tempfile, time, urllib.request, zipfile

import importlib.util as _ilu
_sp = _ilu.spec_from_file_location("ed25519_verify", os.path.join(os.path.dirname(os.path.abspath(__file__)), "ed25519_verify.py"))
ed25519_verify = _ilu.module_from_spec(_sp); _sp.loader.exec_module(ed25519_verify)

DEFAULT_INDEX = "https://github.com/indicaindependent/phd-gatlin/releases/latest/download/belts-index.json"
PUBKEY_HEX = os.environ.get("PHD_UPDATE_PUBKEY", "")   # set at release time; empty = updates refused (fail closed)
MAX_ZIP = 8 * 1024 * 1024; MAX_FILE = 2 * 1024 * 1024; MAX_FILES = 40
VERSION = re.compile(r"^\d{4}\.\d{2}\.\d{2}(\.\d+)?$")

class UpdateError(Exception):
    pass

def _vkey(v):
    return tuple(int(x) for x in v.split("."))

def _get(url, limit, timeout=10, opener=None):
    if not url.startswith("https://"):
        raise UpdateError("refusing a non-HTTPS update URL")
    op = opener or urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    with op.open(urllib.request.Request(url, headers={"User-Agent": "PHD-Gatlin-updater"}), timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit: raise UpdateError("download larger than allowed")
    return data

def installed_versions(home):
    out = {}
    bdir = os.path.join(home, "belts")
    for name in os.listdir(bdir) if os.path.isdir(bdir) else []:
        f = os.path.join(bdir, name, "belt.json")
        try:
            b = json.load(open(f)); out[b["belt_id"]] = (b["version"], name)
        except (OSError, ValueError, KeyError):
            pass
    return out

def _safe_extract(blob, dest):
    z = zipfile.ZipFile(io.BytesIO(blob))
    names = [i for i in z.infolist() if not i.is_dir()]
    if not names or len(names) > MAX_FILES: raise UpdateError("unexpected number of files in the belt archive")
    for i in names:
        n = i.filename
        if n.startswith("/") or "\\" in n or ".." in n.split("/") or not re.fullmatch(r"[A-Za-z0-9._/-]+", n):
            raise UpdateError(f"unsafe name in the belt archive: {n!r}")
        if (i.external_attr >> 16) & 0o170000 not in (0, 0o100000): raise UpdateError(f"not a plain file: {n!r}")
        if i.file_size > MAX_FILE: raise UpdateError(f"file too large: {n!r}")
    tops = {i.filename.split("/")[0] for i in names}
    if len(tops) != 1 or not all("/" in i.filename for i in names): raise UpdateError("a belt archive must hold exactly one folder")
    for i in names:
        rel = i.filename.split("/", 1)[1]
        if "/" in rel: raise UpdateError("nested folders are not allowed in a belt")
        with open(os.path.join(dest, rel), "wb") as f: f.write(z.read(i))

def check_and_update(home, load_belt, index_url=None, pubkey_hex=None, opener=None, keep=3):
    """Returns {'status': 'offline'|'ok'|'error', 'updated': [...], 'notices': [...]}. Never raises."""
    res = {"status": "ok", "updated": [], "notices": [], "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    url = index_url or os.environ.get("PHD_UPDATE_INDEX", DEFAULT_INDEX)
    key = bytes.fromhex(pubkey_hex if pubkey_hex is not None else PUBKEY_HEX) if (pubkey_hex or PUBKEY_HEX) else b""
    if not key:
        res["status"] = "disabled"; return res   # no publisher key in this build: updates are off, nothing is fetched
    try:
        raw = _get(url, 256 * 1024, opener=opener); sig = _get(url + ".sig", 1024, opener=opener)
    except UpdateError as e:
        res.update(status="error"); res["notices"].append(str(e)); return res
    except Exception:
        res["status"] = "offline"; return res     # offline or unreachable: say nothing, the TTL warnings speak
    if len(key) != 32 or not ed25519_verify.verify(key, raw, sig):
        res.update(status="error"); res["notices"].append("Belt update skipped: the update list is not signed by the publisher. Your current belts keep working."); return res
    st_path = os.path.join(home, "belt-update-state.json")
    try: state = json.load(open(st_path))
    except (OSError, ValueError): state = {"last_serial": 0, "versions": {}}
    try:
        idx = json.loads(raw)
        if idx.get("format") != "phd-belts-index/1": raise ValueError("unknown index format")
        # security grade M3: rollback and freeze protection
        if idx.get("key_id") != key_id(key): raise ValueError("the update list names a different publisher key")
        serial = idx.get("serial")
        if not isinstance(serial, int) or isinstance(serial, bool) or serial < 1: raise ValueError("the update list has no valid serial")
        if serial < int(state.get("last_serial", 0)): raise ValueError("the update list is older than one already seen (possible rollback)")
        exp = datetime.datetime.strptime(str(idx.get("expires_at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        now = datetime.datetime.now(datetime.timezone.utc)
        if exp <= now: raise ValueError("the update list has expired (possible freeze)")
        if exp - now > datetime.timedelta(days=30, minutes=5): raise ValueError("the update list claims to stay valid for more than 30 days")
    except (ValueError, TypeError) as e:
        res.update(status="error"); res["notices"].append(f"Belt update skipped: {e}. Your current belts keep working."); return res
    state["last_serial"] = serial; seen = state.setdefault("versions", {})
    have = installed_versions(home)
    for ent in idx.get("belts", []):
        bid = str(ent.get("belt_id", "")); ver = str(ent.get("version", ""))
        try:
            if not re.fullmatch(r"[a-z0-9-]{3,40}", bid) or not VERSION.match(ver): raise UpdateError("bad entry in the update list")
            if bid in seen and _vkey(ver) < _vkey(seen[bid]): raise UpdateError(f"version {ver} is older than {seen[bid]}, already installed once (possible rollback)")
            if bid in have and _vkey(have[bid][0]) >= _vkey(ver): continue
            blob = _get(ent["url"], MAX_ZIP, opener=opener)
            import hashlib
            if hashlib.sha256(blob).hexdigest() != ent.get("sha256"): raise UpdateError("download does not match the signed SHA-256")
            stage = tempfile.mkdtemp(prefix="phd-belt-", dir=home)
            try:
                _safe_extract(blob, stage)
                b = json.load(open(os.path.join(stage, "belt.json")))
                if b.get("belt_id") != bid or b.get("version") != ver: raise UpdateError("belt.json does not match the update list")
                load_belt(stage)   # every cartridge hash-checked; raises on any problem
                bdir = os.path.join(home, "belts"); os.makedirs(bdir, exist_ok=True)
                target = os.path.join(bdir, have[bid][1] if bid in have else bid)
                if os.path.exists(target):
                    arch = os.path.join(home, "belts-archive"); os.makedirs(arch, exist_ok=True)
                    old_ver = have[bid][0] if bid in have else "unknown"
                    shutil.move(target, os.path.join(arch, f"{bid}-{old_ver}-{int(time.time())}"))
                    olds = sorted((x for x in os.listdir(arch) if x.startswith(bid + "-")), key=lambda x: os.path.getmtime(os.path.join(arch, x)))
                    for x in olds[:-keep]: shutil.rmtree(os.path.join(arch, x), ignore_errors=True)
                shutil.move(stage, target)
                res["updated"].append({"belt_id": bid, "version": ver}); seen[bid] = ver
            finally:
                if os.path.isdir(stage): shutil.rmtree(stage, ignore_errors=True)
        except Exception as e:
            res["status"] = "error"
            res["notices"].append(f"Belt {bid or '?'} update skipped: {e}. Your current belt keeps working.")
    for bid, (ver, _) in have.items():
        if bid not in seen or _vkey(ver) > _vkey(seen[bid]): seen[bid] = ver
    try:
        tmpf = st_path + ".tmp"; json.dump(state, open(tmpf, "w")); os.replace(tmpf, st_path)
    except OSError:
        pass
    return res

def key_id(key):
    """First 16 hex of SHA-256 over the raw 32-byte publisher key; the signed index must name it."""
    import hashlib
    return hashlib.sha256(key).hexdigest()[:16]
