#!/usr/bin/env python3
"""Upgrade over the top, on a real Windows runner. The runner has no Intel or AMD graphics: the Vulkan path is NOT tested here.

  old        (the base version's installed Python) set PHD Gatlin up with the real llama.cpp CPU build, certificate, hosts line and
             passphrase, add a document, and leave it RUNNING.
  new        (the new version's installed Python, after msiexec put it over the base) the old copy is gone, the data is kept, nothing
             large downloads again, the new version starts and answers; a made-up belt is added (the routing model downloads once,
             with progress, and starts) and removed; the support zip holds no passphrase, question or user name.
  quit       Quit stops PHD Gatlin and the model servers it started.
  uninstall  after msiexec /x: no certificate, no hosts line, no Firefox setting we added; the data is kept.
The 12 GB chat model is a stand-in (tests/stub_chat_server.py, run with the runner's own Python so the installer never
meets it). The 300 MB routing model is the real one."""
import base64, hashlib, http.client, io, json, os, ssl, subprocess, sys, time, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import phd_fixtures as F
INST = os.path.join(os.environ["ProgramFiles"], "PHD Gatlin"); APP = os.path.join(INST, "app")
DATA = os.path.join(os.environ["LOCALAPPDATA"], "PHD Gatlin"); HOSTS = os.path.join(os.environ["SystemRoot"], "System32", "drivers", "etc", "hosts")
PASS = "a long enough passphrase for the upgrade test"; QUESTION = "PLANTED-QUESTION what torque for lug nuts"
ROOT_CN = "PHD Gatlin Local Root (phd.home.arpa only)"; SNAP = os.path.join(os.environ.get("RUNNER_TEMP", DATA), "phd-snap.json")
NEWV = open(os.path.join(os.path.dirname(HERE), "VERSION")).read().strip(); BASEV = "0.4.2"
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name, flush=True)
    else: bad += 1; print("FAIL", name, "|", str(info)[:900], flush=True)
def ps(cmd): return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd], capture_output=True, text=True)
def ctx():
    c = ssl.create_default_context(); c.load_verify_locations(os.path.join(DATA, "certs", "root.crt")); return c
def call(path, body=None, ck=None, timeout=60):
    c = http.client.HTTPSConnection("phd.home.arpa", 443, timeout=timeout, context=ctx()); h = {"X-PHD": "1", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    c.request("POST" if body is not None else "GET", path, json.dumps(body) if body is not None else None, h); r = c.getresponse(); raw = r.read()
    return r.status, raw, r.getheader("Set-Cookie")
def wait_page(secs=600):
    t0 = time.time()
    while time.time() - t0 < secs:
        try:
            if call("/api/me", timeout=10)[0] in (200, 401): return True
        except Exception:
            pass
        time.sleep(5)
    return False
def ours():
    # the query's own PowerShell process has 'phd_launch' in its command line: leave it out
    r = ps("Get-CimInstance Win32_Process | Where-Object { $_.Name -ne 'powershell.exe' -and ($_.CommandLine -match 'phd_launch' -or $_.Name -eq 'llama-server.exe') } | "
           "Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Compress")
    try: j = json.loads(r.stdout or "[]"); return j if isinstance(j, list) else [j]
    except ValueError: return []
def tail(n):
    for d in (os.path.join(DATA, "logs", n), os.path.join(DATA, n)):
        if os.path.exists(d): return open(d, errors="replace").read()[-900:]
    return ""
def login():
    s, _, ck = call("/api/login", {"p": PASS}); return s, (ck or "").split(";")[0]

phase = sys.argv[1]
if phase == "old":
    import importlib.util
    sp = importlib.util.spec_from_file_location("setup_server", os.path.join(APP, "windows", "setup_server.py")); WS = importlib.util.module_from_spec(sp); sp.loader.exec_module(WS)
    t("this is the base install", open(os.path.join(INST, "app", "VERSION")).read().strip() == BASEV if os.path.exists(os.path.join(INST, "app", "VERSION")) else True)
    subprocess.Popen(["python", os.path.join(HERE, "stub_chat_server.py"), "8091"], creationflags=0x00000008 | 0x00000200)   # DETACHED, own group
    comp = json.load(open(os.path.join(APP, "windows", "components.json")))
    blob = b"stand-in for the 12 GB chat model"; os.makedirs(os.path.join(DATA, "models"), exist_ok=True)
    open(os.path.join(DATA, "models", "gpt-oss-20b-MXFP4.gguf"), "wb").write(blob)
    comp["models"]["chat"] = {"name": "gpt-oss-20b-MXFP4.gguf", "url": "https://example.invalid/unused", "size": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
    wz = WS.Wizard(DATA, components=comp); wz.operator(True, WS.OPERATOR_TEXT); wz.hardware(); wz.start_downloads()
    t0 = time.time()
    while wz.progress["state"] == "running" and time.time() - t0 < 900: time.sleep(5)
    t(BASEV + " setup downloads the real llama.cpp CPU build", wz.progress["state"] == "done", wz.progress)
    wz.certs(); t(BASEV + "'s admin step succeeds", (wz.elevate() or {}).get("ok"))
    wz.passphrase(PASS); wz.finish()
    t(BASEV + " is running and its page answers", wait_page(), tail("launcher.log"))
    os.makedirs(os.path.join(DATA, "docs"), exist_ok=True)
    did = "0123456789abcdef0123456789abcdef"
    open(os.path.join(DATA, "docs", did + ".json"), "w").write(json.dumps({"format": "phd-doc/1", "id": did, "title": "Kept across the upgrade", "type": "note",
        "sections": [], "sources": [], "experts": [], "created_at": "2026-12-29T00:00:00Z", "updated_at": "2026-12-29T00:00:00Z", "revisions": []}))
    snap = {"llama": sorted(os.listdir(os.path.join(DATA, "llama"))), "model_mtime": os.path.getmtime(os.path.join(DATA, "models", "gpt-oss-20b-MXFP4.gguf")),
            "pass": hashlib.sha256(open(os.path.join(DATA, "pass.json"), "rb").read()).hexdigest()}
    json.dump(snap, open(SNAP, "w"))
    t(BASEV + " is left running for the upgrade", any("phd_launch" in str(p.get("CommandLine")) for p in ours()), ours())

elif phase == "new":
    snap = json.load(open(SNAP))
    pyf = os.listdir(os.path.join(INST, "python")); t("the new Python is in place and the old one is gone", "python314.dll" in pyf and "python312.dll" not in pyf and "python312._pth" not in pyf and "python312.zip" not in pyf and sys.version_info[:2] == (3, 14), pyf)
    t(NEWV + " is installed over the top", open(os.path.join(APP, "VERSION")).read().strip() == NEWV)
    t("the installer stopped the old copy that was still running", not any("phd_launch" in str(p.get("CommandLine")) for p in ours()), ours())
    t("data kept: passphrase, settings, document and engine folder", hashlib.sha256(open(os.path.join(DATA, "pass.json"), "rb").read()).hexdigest() == snap["pass"]
      and json.load(open(os.path.join(DATA, "settings.json"))).get("setup_complete") and os.path.exists(os.path.join(DATA, "docs", "0123456789abcdef0123456789abcdef.json"))
      and sorted(os.listdir(os.path.join(DATA, "llama"))) == snap["llama"])
    t("nothing large downloaded again (the model file is untouched)", os.path.getmtime(os.path.join(DATA, "models", "gpt-oss-20b-MXFP4.gguf")) == snap["model_mtime"])
    menu = os.path.join(os.environ["ProgramData"], "Microsoft", "Windows", "Start Menu", "Programs", "PHD Gatlin")
    t("three Start menu items, including save log for support", len(os.listdir(menu)) == 3 and any("support" in n.lower() for n in os.listdir(menu)), os.listdir(menu))
    r = subprocess.run(["reg", "query", r"HKLM\SOFTWARE\Policies\Mozilla\Firefox\Certificates", "/v", "ImportEnterpriseRoots"], capture_output=True, text=True)
    t("the installer turned on Firefox's trust of the Windows certificate store", r.returncode == 0 and "0x1" in r.stdout, r.stdout + r.stderr)
    subprocess.Popen([os.path.join(INST, "python", "pythonw.exe"), os.path.join(APP, "windows", "phd_launch.py")], creationflags=0x08000000)
    t(NEWV + " starts and its page answers over trusted HTTPS", wait_page(), tail("launcher.log"))
    s, ck = login(); t("the old passphrase still signs in", s == 200)
    s, raw, _ = call("/api/status", ck=ck); st = json.loads(raw or b"{}")
    t("the running version is the new one and it knows it was upgraded", st.get("version") == NEWV and st.get("upgraded_from"), st)
    t("after the upgrade the hardware was checked again", "hardware_check" in json.load(open(os.path.join(DATA, "settings.json"))))
    s, raw, _ = call("/api/chat", {"m": QUESTION}, ck, timeout=120)
    s3, raw3, _ = call("/api/chat", {"m": "Write one line about paint", "stream": True}, ck, timeout=120)
    t("live answers finish on Windows", s3 == 200 and json.loads(raw3.splitlines()[-1]).get("stage") == "done", raw3[:300])
    t("the model servers have a private key", len(open(os.path.join(DATA, "model.key")).read()) >= 32)
    t("the new version answers", s == 200, (s, raw[:300]))
    s, raw, _ = call("/api/docs", ck=ck); t("the document from the older version is listed", b"Kept across the upgrade" in raw, raw[:200])
    src = os.path.join(os.environ.get("RUNNER_TEMP", DATA), "beltsrc", "made-up-belt"); F.make_belt(src, belt_id="made-up-belt")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in os.listdir(src): z.write(os.path.join(src, f), "made-up-belt/" + f)
    s, raw, _ = call("/api/belts/add", {"zip_b64": base64.b64encode(buf.getvalue()).decode()}, ck, timeout=120)
    added = s == 200 and "made-up-belt" in json.loads(raw).get("added", [])
    t("a made-up belt is added (hashes checked)", added, raw[:300])
    t0 = time.time(); seen = set(); emb = {}
    while added and time.time() - t0 < 900:
        _, raw, _ = call("/api/status", ck=ck); emb = json.loads(raw).get("embed", {}); seen.add(emb.get("status"))
        if emb.get("status") in ("ready", "error", "not running"): break
        time.sleep(3)
    ef = os.path.join(DATA, "models", "embeddinggemma-300M-Q8_0.gguf")
    t("the routing model downloads once (SHA-256 checked) and starts", emb.get("status") == "ready" and os.path.exists(ef) and os.path.getsize(ef) > 100_000_000, (emb, seen, tail("server.log")))
    _, raw, _ = call("/api/belts", ck=ck); n = len(json.loads(raw).get("cartridges", []))
    t("the belt's 14 experts load without a restart", n == 14, raw[:300])
    s, raw, _ = call("/api/belts/made-up-belt", ck=ck); t("the belt window opens", s == 200 and len(json.loads(raw)["experts"]) == 14, raw[:200])
    call("/api/belts/set", {"ids": ["made-up-belt"], "on": False}, ck); _, raw, _ = call("/api/belts", ck=ck); t("the belt switches off and stays installed", json.loads(raw).get("cartridges") == [] and any(b["id"] == "made-up-belt" for b in json.loads(call("/api/status", ck=ck)[1])["belts"]), raw[:200])
    s, _, _ = call("/api/belts/remove", {"id": "made-up-belt"}, ck); _, raw2, _ = call("/api/belts", ck=ck)
    t("the belt is removed and the app keeps working", s == 200 and json.loads(raw2).get("cartridges") == [], raw2[:200])
    s, blob, _ = call("/api/support-zip", ck=ck)
    names = zipfile.ZipFile(io.BytesIO(blob)).namelist() if s == 200 else []
    every = b"".join(zipfile.ZipFile(io.BytesIO(blob)).read(n) for n in names)
    user = os.environ.get("USERNAME", "")
    t("the support zip has the logs and no passphrase, question or user name", s == 200 and any(n.startswith("logs/") for n in names) and PASS.encode() not in every
      and QUESTION.encode() not in every and (len(user) < 3 or user.encode() not in every), (s, names))

elif phase == "quit":
    s, ck = login(); s2, _, _ = call("/api/quit", {}, ck); time.sleep(12)
    left = ours(); t("Quit stops PHD Gatlin and the model servers it started", s2 == 200 and not left, left)
    r = subprocess.run([os.path.join(INST, "python", "python.exe"), os.path.join(APP, "windows", "phd_launch.py"), "--support-zip"], capture_output=True, text=True, timeout=120)
    t("the Start menu support item works while the app is closed", r.returncode == 0, r.stdout + r.stderr)

elif phase == "uninstall":
    st = subprocess.run(["certutil", "-store", "Root", ROOT_CN], capture_output=True, text=True)
    t("uninstall removed the certificate", "PHD Gatlin Local Root" not in st.stdout, st.stdout[-300:])
    t("uninstall removed the hosts line", "phd.home.arpa" not in open(HOSTS).read())
    r = subprocess.run(["reg", "query", r"HKLM\SOFTWARE\Policies\Mozilla\Firefox\Certificates", "/v", "ImportEnterpriseRoots"], capture_output=True, text=True)
    t("uninstall removed the Firefox setting it added", r.returncode != 0, r.stdout)
    t("uninstall kept the user's data", os.path.exists(os.path.join(DATA, "pass.json")) and os.path.exists(os.path.join(DATA, "docs")))
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
