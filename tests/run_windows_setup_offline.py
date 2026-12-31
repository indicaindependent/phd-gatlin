#!/usr/bin/env python3
"""Offline tests for the Windows one-PC setup core (runs on Linux CI): hardware verdicts, resumable SHA-256-checked
downloads, the home.arpa-only local root (same nameConstraints bytes as Pin 0), the hosts block, the elevated step
(with a recorded certutil), and the web server over HTTPS on phd.home.arpa."""
import datetime, hashlib, http.server, importlib.util, json, os, shutil, ssl, subprocess, sys, tempfile, threading, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
import phd_fixtures as F
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])
sp = importlib.util.spec_from_file_location("phd_setup", os.path.join(ROOT, "windows", "phd_setup.py")); S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)
tmp = tempfile.mkdtemp(prefix="phd-win-")

# ---- hardware
class R:
    def __init__(self, out): self.stdout = out; self.returncode = 0
fake = lambda out: (lambda *a, **k: R(out))
def nosmi(*a, **k): raise FileNotFoundError
h = S.hardware(run=fake("NVIDIA GeForce RTX 3060, 12288\n"), ram_mib=32768, free_mib=200000)
t("12 GB NVIDIA card: runs on the graphics card", h["backend"] == "cuda" and h["ok"] and "RTX 3060" in h["verdict"], h)
h = S.hardware(run=fake("NVIDIA GeForce RTX 5070, 12227\n"), ram_mib=32768, free_mib=200000)
t("a 12 GB card that reports 12,227 MiB still runs on the graphics card", h["backend"] == "cuda" and "(12 GB)" in h["verdict"], h)
h = S.hardware(run=fake("NVIDIA GeForce GTX 1080 Ti, 11264\n"), ram_mib=32768, free_mib=200000)
t("an 11 GB card falls back to the processor", h["backend"] == "cpu" and "has 11 GB" in h["verdict"], h)
h = S.hardware(run=fake("NVIDIA GeForce RTX 3070, 8192\n"), ram_mib=32768, free_mib=200000)
t("8 GB card: processor fallback, said plainly, speed marked unmeasured", h["backend"] == "cpu" and "much slower" in h["verdict"] and "not measured" in h["verdict"], h)
h = S.hardware(run=nosmi, ram_mib=8192, free_mib=5000)
h16 = S.hardware(run=fake("NVIDIA GeForce RTX 3060, 12288\n"), ram_mib=15982, free_mib=200000)
t("a 16 GB PC (15,982 MiB reported) passes the memory check", h16["ok"], h16)
t("no NVIDIA, low memory and disk: both problems named", h["backend"] == "cpu" and not h["ok"] and len(h["problems"]) == 2, h)

# ---- downloads over local HTTPS with Range support
crt, ck = os.path.join(tmp, "c.pem"), os.path.join(tmp, "ck.pem")
subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", ck, "-out", crt, "-days", "2", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"], check=True, capture_output=True)
BLOB = os.urandom(3 * 1024 * 1024 + 123); SHA = hashlib.sha256(BLOB).hexdigest(); SEEN = []
class Srv(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        rg = self.headers.get("Range"); SEEN.append(rg)
        if self.path == "/busy" and len([1 for x in SEEN if x == "busy"]) < 2:
            SEEN.append("busy"); self.send_response(503); self.end_headers(); return
        if rg:
            start = int(rg.split("=")[1].split("-")[0]); body = BLOB[start:]; self.send_response(206)
        else: body = BLOB; self.send_response(200)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Srv); sc = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); sc.load_cert_chain(crt, ck); srv.socket = sc.wrap_socket(srv.socket, server_side=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=crt)))
URL = f"https://127.0.0.1:{srv.server_address[1]}/model.gguf"; dest = os.path.join(tmp, "model.gguf")
S.download(URL, dest, SHA, len(BLOB), opener=op)
t("a download is kept only when its SHA-256 matches", os.path.exists(dest) and S._sha_file(dest) == SHA)
os.remove(dest); open(dest + ".part", "wb").write(BLOB[:1000000]); SEEN.clear()
S.download(URL, dest, SHA, len(BLOB), opener=op)
t("an interrupted download resumes with a Range request", SEEN == ["bytes=1000000-"] and S._sha_file(dest) == SHA, SEEN)
os.remove(dest)
try: S.download(URL, dest, "0" * 64, len(BLOB), opener=op); t("a wrong SHA-256 is refused and the partial file deleted", False)
except S.SetupError: t("a wrong SHA-256 is refused and the partial file deleted", not os.path.exists(dest) and not os.path.exists(dest + ".part"))
try: S.download("http://example.org/x", dest, SHA); t("a non-HTTPS download is refused", False)
except S.SetupError: t("a non-HTTPS download is refused", True)
os.remove(dest) if os.path.exists(dest) else None; SEEN.clear()
S.download(URL.rsplit("/", 1)[0] + "/busy", dest, SHA, len(BLOB), opener=op, pause=0)
t("a busy server (503) is retried until it answers", S._sha_file(dest) == SHA and SEEN.count("busy") == 2, SEEN)
srv.shutdown()

# ---- local root and leaf
cdir = os.path.join(tmp, "certs"); c = S.make_ca(cdir)
der = subprocess.run(["openssl", "x509", "-in", c["root"], "-outform", "DER"], capture_output=True, check=True).stdout
i = der.index(bytes.fromhex("0603551d1e")) + 5; crit = der[i:i + 3] == b"\x01\x01\xff"; i += 3; L = der[i + 1]; nc = der[i + 2:i + 2 + L].hex().upper()
PHD_NC = "3045A011300F820D7068642E686F6D652E61727061A130300A87080000000000000000302287200000000000000000000000000000000000000000000000000000000000000000"
t("the local root's name constraint is critical: phd.home.arpa only, no IPs (narrower than Pin 0 on purpose)", crit and nc == PHD_NC, nc)
t("the root passes its own pre-trust check", S.check_root(c["root"]) is not None)
from cryptography import x509 as _x; from cryptography.x509.oid import NameOID as _N; from cryptography.hazmat.primitives import hashes as _h, serialization as _s; from cryptography.hazmat.primitives.asymmetric import ec as _ec
def _evil(dirn, permitted, cn=S.ROOT_CN, pathlen=0):
    os.makedirs(dirn, exist_ok=True); k = _ec.generate_private_key(_ec.SECP256R1()); n = _x.Name([_x.NameAttribute(_N.COMMON_NAME, cn)]); now = datetime.datetime.now(datetime.timezone.utc)
    b = _x.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(_x.random_serial_number()).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=30)).add_extension(_x.BasicConstraints(ca=True, path_length=pathlen), critical=True)
    if permitted: b = b.add_extension(_x.NameConstraints(permitted_subtrees=[_x.DNSName(p) for p in permitted], excluded_subtrees=None), critical=True)
    open(os.path.join(dirn, "root.crt"), "wb").write(b.sign(k, _h.SHA256()).public_bytes(_s.Encoding.PEM))
evcalls = []
for label, args in (("an unrestricted root", (None,)), ("a home.arpa-wide root", (["home.arpa"],)), ("a root with the right name but no pathlen limit", (["phd.home.arpa"], S.ROOT_CN, None))):
    ed_ = os.path.join(tmp, "evil-" + str(len(evcalls))); _evil(ed_, *args); evcalls.append(label)
    rec_calls = []
    try: S.admin_apply(ed_, run=lambda a, **k: rec_calls.append(a) or type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})(), hosts=os.path.join(tmp, "h-evil"), ff_dirs=[], trust_dir=os.path.join(tmp, "trust-evil")); ok_ = False
    except S.SetupError: ok_ = True
    t(f"the elevated step refuses a swapped certificate ({label}) before certutil runs", ok_ and rec_calls == [], rec_calls)
old = os.path.join(tmp, "old-certs"); _evil(old, ["home.arpa"]); S.make_ca(old)
t("an older, broader root left on disk is replaced, not reused", S.check_root(os.path.join(old, "root.crt")) is not None)
v = subprocess.run(["openssl", "verify", "-CAfile", c["root"], "-verify_hostname", "phd.home.arpa", c["leaf"]], capture_output=True, text=True)
t("the phd.home.arpa leaf verifies against the root", v.returncode == 0, v.stdout + v.stderr)
fp1 = c["root_sha256"]; c2 = S.make_ca(cdir)
t("re-running setup keeps the same root (no new trust prompt)", c2["root_sha256"] == fp1)
t("the leaf is renewed only near expiry", not S.leaf_needs_renewal(cdir) and S.leaf_needs_renewal(cdir, now=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=380)))

# ---- hosts
hp = os.path.join(tmp, "hosts"); open(hp, "w", newline="").write("# Copyright (c) Microsoft\r\n127.0.0.1 localhost\r\n")
S.hosts_add(hp); S.hosts_add(hp); txt = open(hp, newline="").read()
t("hosts: one managed block, even after two runs, other lines kept, CRLF kept", txt.count(S.BEGIN) == 1 and "127.0.0.1 phd.home.arpa\r\n" in txt and "127.0.0.1 localhost" in txt, txt)
t("hosts: a one-time backup is taken", open(hp + ".phd-backup").read().count("phd.home.arpa") == 0)
S.hosts_remove(hp); t("hosts: uninstall removes only our block", "phd.home.arpa" not in open(hp).read() and "localhost" in open(hp).read())

# ---- the elevated step, with a recorded certutil
calls = []; seen = []
def rec(args, **k):
    calls.append(args)
    if args[:2] == ["certutil", "-addstore"]: seen.append(open(args[-1], "rb").read())
    return R("CertUtil: -addstore command completed successfully.")
ff = os.path.join(tmp, "Mozilla Firefox"); os.makedirs(os.path.join(ff, "distribution"))
json.dump({"policies": {"DisableTelemetry": True}}, open(os.path.join(ff, "distribution", "policies.json"), "w"))
tdir = os.path.join(tmp, "programdata-phd"); S.admin_apply(cdir, run=rec, hosts=hp, ff_dirs=[ff], trust_dir=tdir)
ic = [c for c in calls if c[0] == "icacls"]; cu = [c for c in calls if c[0] == "certutil"]
t("the trust copy goes to an admin-only folder first (icacls: no inheritance, Administrators and SYSTEM only)", len(ic) == 1 and ic[0][1] == tdir and "/inheritance:r" in ic[0] and calls.index(ic[0]) < calls.index(cu[0]), calls)
t("certutil trusts the checked copy, byte-identical to root.crt, never the user-writable file", cu[0][-1] == os.path.join(tdir, "root-trusted.crt") and seen == [open(os.path.join(cdir, "root.crt"), "rb").read()], cu)
t("the trust copy is removed again afterwards", not os.path.exists(tdir))
calls[:] = cu + [c for c in calls if c[0] not in ("icacls", "certutil")]
pol = json.load(open(os.path.join(ff, "distribution", "policies.json")))
t("elevated step: certutil adds the root to the machine Root store", calls and calls[0][:4] == ["certutil", "-addstore", "-f", "Root"], calls)
t("elevated step: Firefox trusts Windows roots, its other policies kept", pol["policies"]["Certificates"]["ImportEnterpriseRoots"] is True and pol["policies"]["DisableTelemetry"] is True, pol)
t("elevated step: hosts line added", "phd.home.arpa" in open(hp).read())
tp = S.root_thumbprint(cdir); calls.clear(); S.admin_remove(tp, run=rec, hosts=hp)
t("uninstall step: certutil removes the root by its SHA-1 thumbprint, hosts line removed", len(tp) == 40 and calls[0] == ["certutil", "-delstore", "Root", tp] and "phd.home.arpa" not in open(hp).read(), calls)
# ---- as administrator, never write where the user can (a planted link would send the write somewhere else)
W_ = os.path.join(tmp, "win"); PF, LA, PD, SAFE = (os.path.join(W_, x) for x in ("Program Files", "Local", "ProgramData", "protected"))
for d in (os.path.join(PF, "Mozilla Firefox"), os.path.join(PF, "Firefox ESR"), os.path.join(LA, "Mozilla Firefox"), os.path.join(W_, "Program Files Fake", "Firefox"), PD, SAFE): os.makedirs(d)
os.symlink(SAFE, os.path.join(LA, "Mozilla Firefox", "distribution")); os.symlink(os.path.join(LA, "Mozilla Firefox"), os.path.join(PF, "Linked Firefox")); os.symlink(SAFE, os.path.join(PD, "PHD Gatlin"))
real_env = {k: os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData", "LOCALAPPDATA")}; os.environ.update({"ProgramFiles": PF, "ProgramData": PD, "LOCALAPPDATA": LA}); os.environ.pop("ProgramFiles(x86)", None)
listed = {"HKLM": [os.path.join(PF, "Firefox ESR"), os.path.join(PF, "Linked Firefox"), os.path.join(W_, "Program Files Fake", "Firefox"), os.path.join(PF, "..", "Local", "Mozilla Firefox")], "HKCU": [os.path.join(LA, "Mozilla Firefox")]}
asked = []
def reg(args, **k):
    asked.append(args)
    if args[:2] == ["certutil", "-addstore"]: seen.append(open(args[-1], "rb").read())
    if args[:2] == ["reg", "query"] and "Install Directory" in args: return R("".join(f"    Install Directory    REG_SZ    {d}\n" for d in listed[args[2][:4]]))
    if args[:2] == ["reg", "query"]: r = R(""); r.returncode = 1; return r
    return R("")
hq = os.path.join(tmp, "hosts-links"); open(hq, "w").write("127.0.0.1 localhost\n"); seen.clear()
S.admin_apply(cdir, run=reg, hosts=hq); wrote = sorted(os.path.relpath(os.path.join(a, x), W_) for a, _, n in os.walk(W_) for x in n)
want = sorted(os.path.join("Program Files", f, "distribution", x) for f in ("Mozilla Firefox", "Firefox ESR") for x in ("policies.json", "phd-gatlin-added.txt"))
t("the elevated step writes Firefox files only under Program Files, links and look-alike names included", wrote == want, wrote)
t("the per-user Firefox list is not even read, and the policy for every Firefox is still set", not any("HKCU" in str(a) for a in asked) and any(a[:3] == ["reg", "add", S.FF_POLICY_KEY] for a in asked), asked)
t("a link planted at ProgramData\\PHD Gatlin is not followed, and no certificate copy is left", os.listdir(SAFE) == [] and os.listdir(PD) == ["PHD Gatlin"] and len(seen) == 1, (os.listdir(SAFE), os.listdir(PD)))
open(os.path.join(SAFE, "root-trusted.crt"), "w").write("someone else's"); m = os.path.join(LA, "Mozilla Firefox", "distribution"); open(os.path.join(m, "policies.json"), "w").write("{}"); open(os.path.join(m, "phd-gatlin-added.txt"), "w").write("x")
S.admin_remove_all(run=reg, hosts=hq); left = sorted(os.listdir(SAFE))
t("uninstall removes ours and deletes nothing through a planted link", left == ["phd-gatlin-added.txt", "policies.json", "root-trusted.crt"] and not any(os.listdir(os.path.join(PF, f, "distribution")) for f in ("Mozilla Firefox", "Firefox ESR")), left)
os.remove(os.path.join(PD, "PHD Gatlin")); os.makedirs(os.path.join(PD, "PHD Gatlin")); open(os.path.join(PD, "PHD Gatlin", "root-trusted.crt"), "w").write("old"); S.admin_remove_all(run=reg, hosts=hq)
t("uninstall removes the copy an older version left", os.listdir(PD) == [], os.listdir(PD))
taken = os.path.join(tmp, "taken"); os.makedirs(taken); asked.clear()
try: S.admin_apply(cdir, run=reg, hosts=hq, ff_dirs=[], trust_dir=taken); err = None
except FileExistsError as x: err = x
t("a trust folder someone else made first is refused before certutil runs", err is not None and err.phd_stage == 21 and asked == [], (err, asked))
for k, v in real_env.items(): os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
# ---- as administrator, nothing comes from the user's environment, current folder or files unchecked
class As:   # a module that says it is Windows, everything else real
    def __init__(self, m, **k): self.__dict__.update(k, _m=m)
    def __getattr__(self, n): return getattr(self._m, n)
ran = []; keep = (S.os, S.subprocess, S.known_folder)
S.os = As(os, name="nt"); S.subprocess = As(subprocess, run=lambda a, **k: ran.append((a, k)) or R("")); S.known_folder = lambda n: "/real/" + n
sr = os.environ.get("SystemRoot"); os.environ["SystemRoot"] = "/planted"
try: where = S.hosts_path(); S.system_run(["certutil", "-x"], text=True)
finally: S.os, S.subprocess, S.known_folder = keep; os.environ.pop("SystemRoot") if sr is None else os.environ.__setitem__("SystemRoot", sr)
t("the hosts file is found through Windows, not the SystemRoot variable", where == "/real/System/drivers/etc/hosts", where)
t("the Windows folder IDs match Microsoft's published list", {k: v.upper() for k, v in S.KNOWN.items()} == {"ProgramFiles": "905E63B6-C1BF-494E-B29C-65B732D3D21A", "ProgramFiles(x86)": "7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E", "ProgramData": "62AB5D82-FDC1-4DC3-A9DD-070D1D495D97", "System": "1AC14E77-02E7-4E5D-B744-2EB1AE5198B7"}, S.KNOWN)
t("Windows tools are started from System32 by full path", ran == [(["/real/System/certutil.exe", "-x"], {"text": True, "cwd": "/real/System"})], ran)
def removed(d):
    c = []; S.admin_remove_local(d, run=lambda a, **k: c.append(a) or R(""), hosts=hr); return [a[-1] for a in c if a[:2] == ["certutil", "-delstore"]]
hr = os.path.join(tmp, "hosts-remove"); open(hr, "w").write("127.0.0.1 localhost\n"); S.hosts_add(hr)
t("remove from the Start menu uses our certificate's thumbprint, and clears the address", removed(cdir) == [S.root_thumbprint(cdir)] and "phd.home.arpa" not in open(hr).read())
sw = os.path.join(tmp, "swapped"); os.makedirs(sw); shutil.copy(os.path.join(cdir, "leaf.crt"), os.path.join(sw, "root.crt"))
t("a swapped or missing root.crt can't get another certificate removed", removed(sw) == [S.ROOT_CN] and removed(os.path.join(tmp, "none")) == [S.ROOT_CN], removed(sw))
try: S.admin_remove("not-a-thumbprint", run=rec, hosts=hp); t("a malformed thumbprint is refused", False)
except S.SetupError: t("a malformed thumbprint is refused", True)

# ---- the web server over HTTPS on phd.home.arpa
stubs = F.start_stubs(); home = os.path.join(tmp, "home"); os.environ["PHD_HOME"] = home; F.make_belt(os.path.join(home, "belts", "b"))
os.environ["PHD_TLS_CERT"], os.environ["PHD_TLS_KEY"] = c["leaf"], c["key"]
sp2 = importlib.util.spec_from_file_location("phd_server", os.path.join(ROOT, "web", "phd_server.py")); W = importlib.util.module_from_spec(sp2); sp2.loader.exec_module(W)
ws = W.serve("127.0.0.1", 0, refresh=False); threading.Thread(target=ws.serve_forever, daemon=True).start(); port = ws.server_address[1]
cu = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--cacert", c["root"], "--resolve", f"phd.home.arpa:{port}:127.0.0.1", f"https://phd.home.arpa:{port}/"], capture_output=True, text=True)
t("PHD Gatlin answers over HTTPS on phd.home.arpa with the local root", cu.stdout == "200", cu.stdout + cu.stderr)
cu2 = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--cacert", c["root"], f"https://127.0.0.1:{port}/"], capture_output=True, text=True)
t("the certificate is not valid for a bare IP address", cu2.stdout == "000", cu2.stdout)
# ---- the hosts file is kept byte for byte, and damage from an older version is put back
hp = os.path.join(tmp, "hosts-enc"); raw = "# B\u00fcro\r\n10.0.0.5 drucker\r\n".encode("cp1252"); open(hp, "wb").write(raw)
S.hosts_add(hp); t("accented letters survive adding our line", open(hp, "rb").read().startswith(raw)); S.hosts_remove(hp); t("and removing it gives back the same bytes", open(hp, "rb").read() == raw)
open(hp, "wb").write(raw.decode("utf-8", "replace").encode("utf-8") + b"10.0.0.9 added-later\r\n"); open(hp + ".phd-backup", "wb").write(raw)
t("a hosts file damaged by 0.4.0 is repaired from the backup, later edits kept", S.hosts_repair(hp) == 1 and open(hp, "rb").read() == raw + b"10.0.0.9 added-later\r\n", open(hp, "rb").read())
t("an undamaged hosts file is not touched", S.hosts_repair(hp) == 0)
ws.shutdown(); [x.shutdown() for x in stubs]; shutil.rmtree(tmp, ignore_errors=True)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
