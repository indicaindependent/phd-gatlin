"""Add, list and remove belts from a zip, safely. Used by the page server ("Belts" panel).

A belt zip holds one or more belt folders (belt.json plus its 14 .pack.json files), or one belt at the zip root.
Before anything is kept:
  - every name in the zip must be a plain relative path (no drive, no leading slash, no "..", no backslash, no links),
  - sizes are capped (zip bombs),
  - each belt must pass load_belt(): every file matches its SHA-256 in belt.json,
  - the belt id must be a plain name; it becomes the folder name under <data>\\belts.
A belt that fails is reported and nothing of it is kept. Belts already installed are untouched unless replaced by the same id.
"""
import io, json, os, re, shutil, stat, tempfile, zipfile

MAX_ZIP_BYTES = 30 * 1024 * 1024
MAX_UNPACKED = 80 * 1024 * 1024
MAX_FILES = 3000
SAFE_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,120}$")
BELT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class BeltError(Exception):
    pass


def _check_names(z):
    total = 0
    infos = z.infolist()
    if len(infos) > MAX_FILES: raise BeltError("The zip has too many files.")
    for i in infos:
        n = i.filename
        if "\\" in n or n.startswith("/") or re.match(r"^[A-Za-z]:", n): raise BeltError("The zip has an unsafe path, so nothing was added.")
        parts = [p for p in n.split("/") if p != ""]
        if any(p in (".", "..") or not SAFE_PART.match(p) for p in parts): raise BeltError("The zip has an unsafe path, so nothing was added.")
        mode = (i.external_attr >> 16) & 0o170000
        if mode and mode not in (stat.S_IFREG, stat.S_IFDIR): raise BeltError("The zip contains a link or special file, so nothing was added.")
        total += i.file_size
        if total > MAX_UNPACKED: raise BeltError("The zip unpacks to more than 80 MB, so nothing was added.")
    return infos


def install_zip(home, blob, load_belt):
    """Returns {"added": [ids], "replaced": [ids]}. Raises BeltError with a plain message."""
    if len(blob) > MAX_ZIP_BYTES: raise BeltError("The file is larger than 30 MB.")
    try: z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile: raise BeltError("That file is not a zip.")
    infos = _check_names(z)
    roots = sorted({os.path.dirname(i.filename.rstrip("/")) for i in infos if i.filename.rstrip("/").split("/")[-1] == "belt.json"})
    if not roots: raise BeltError("No belt.json found in the zip.")
    bdir = os.path.join(home, "belts"); os.makedirs(bdir, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".belt-staging-", dir=home)
    try:
        for i in infos:
            if i.is_dir(): continue
            dest = os.path.join(stage, *i.filename.split("/"))
            if not os.path.abspath(dest).startswith(os.path.abspath(stage) + os.sep): raise BeltError("The zip has an unsafe path, so nothing was added.")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(i) as src, open(dest, "wb") as out: shutil.copyfileobj(src, out)
        ready = []
        for r in roots:
            folder = os.path.join(stage, *r.split("/")) if r else stage
            try:
                meta = json.load(open(os.path.join(folder, "belt.json")))
                bid = str(meta.get("belt_id", ""))
                if not BELT_ID.match(bid): raise BeltError(f"belt id {bid!r} is not a plain name")
                load_belt(folder)
            except BeltError as e:
                raise BeltError(f"{r or 'zip root'}: {e}")
            except Exception as e:
                raise BeltError(f"{r or 'zip root'}: {e}")
            ready.append((bid, folder))
        ids = [b for b, _ in ready]
        if len(set(ids)) != len(ids): raise BeltError("The zip has two belts with the same id.")
        used = {}   # every expert needs its own id: refuse a clash before anything is saved
        for n in sorted(os.listdir(bdir)):
            f = os.path.join(bdir, n)
            if n in ids or n.startswith(".") or n.endswith(".old") or not os.path.isfile(os.path.join(f, "belt.json")): continue
            try: used.update({c["cartridge_id"]: n for c in load_belt(f)})
            except Exception: continue   # a damaged belt is reported in the drum; it must not block adding others
        for bid, folder in ready:
            for c in load_belt(folder):
                if c["cartridge_id"] in used: raise BeltError(f"{bid}: expert id {c['cartridge_id']!r} is already used by the belt {used[c['cartridge_id']]!r}. Give every expert its own id. Nothing was added.")
                used[c["cartridge_id"]] = bid
        added, replaced = [], []
        for bid, folder in ready:
            target = os.path.join(bdir, bid)
            if os.path.exists(target):
                old = target + ".old"; shutil.rmtree(old, ignore_errors=True); os.replace(target, old); replaced.append(bid)
                shutil.copytree(folder, target); shutil.rmtree(old, ignore_errors=True)
            else:
                shutil.copytree(folder, target); added.append(bid)
        return {"added": added, "replaced": replaced}
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def remove(home, belt_id):
    if not BELT_ID.match(str(belt_id or "")): raise BeltError("Not a belt id.")
    target = os.path.join(home, "belts", belt_id)
    if not os.path.isdir(target): raise BeltError("No such belt.")
    shutil.rmtree(target)
    return {"removed": belt_id}


def listing(home, load_belt):
    out = []
    bdir = os.path.join(home, "belts")
    for n in sorted(os.listdir(bdir)) if os.path.isdir(bdir) else []:
        f = os.path.join(bdir, n)
        if not os.path.isdir(f) or n.startswith("."): continue
        item = {"id": n, "title": n, "experts": 0, "ok": False, "error": None}
        try:
            meta = json.load(open(os.path.join(f, "belt.json"))); item["title"] = str(meta.get("title") or n)[:120]
            item["experts"] = len(load_belt(f)); item["ok"] = True
        except Exception as e:
            item["error"] = str(e)[:300]
        out.append(item)
    return out
