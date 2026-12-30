#!/usr/bin/env python3
"""Build the PHD Gatlin Windows installer (MSI) on Linux with msitools' wixl.

What goes in (about 30 MB; the AI models are NOT in the MSI, the setup wizard downloads them, SHA-256 pinned):
  python\   the official Python 3.14.11 embeddable package for Windows x64, checked against the SHA-256 recorded below
  python\Lib\site-packages\   cryptography (+ cffi, pycparser) wheels for win_amd64, checked against PyPI's own digests
  app\      harness\, web\, windows\ (the PHD Gatlin code), LICENSE, NOTICE
Start menu: "PHD Gatlin" (runs the setup wizard the first time, then opens PHD Gatlin) and
"PHD Gatlin: remove address and certificate" (one admin prompt; undoes the hosts line and the trusted local root).
Per-machine install to Program Files; user data stays in %LOCALAPPDATA%\\PHD Gatlin.
Usage: python3 windows/build-msi.py [--version 0.1.0] [--out dist/]
"""
import argparse, hashlib, io, json, os, shutil, subprocess, sys, tempfile, urllib.request, uuid, zipfile

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.dirname(HERE)
PY_URL = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
PY_SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"   # published on python.org for 3.14.11, and measured 2026-12-30
WHEELS = [("cryptography", "50.0.1", "cryptography-50.0.1-cp311-abi3-win_amd64.whl"),
          ("cffi", "2.1.1", "cffi-2.1.1-cp314-cp314-win_amd64.whl"),
          ("pycparser", "3.12", "pycparser-3.12-py3-none-any.whl")]
APP_DIRS = ["harness", "web", "windows", "belts"]
SKIP = {"build-msi.py", "__pycache__", "dist"}
NS = uuid.UUID("6b2e3a1c-7d4f-4e2b-9a8c-5f1e0d2c3b4a")   # fixed namespace: the same file path keeps the same component GUID across builds
UPGRADE_CODE = "4F1C2B7E-9A3D-4C5E-8B6F-1A2D3E4F5A6B"

def fetch(url, sha=None):
    data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "phd-build"}), timeout=120).read()
    if sha and hashlib.sha256(data).hexdigest() != sha: sys.exit(f"SHA-256 mismatch for {url}")
    return data

def pypi_wheel(name, ver, fname):
    meta = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{ver}/json", timeout=60))
    f = next(u for u in meta["urls"] if u["filename"] == fname)
    return fetch(f["url"], f["digests"]["sha256"]), f["digests"]["sha256"]

def stage(root):
    py = os.path.join(root, "python"); os.makedirs(py)
    zipfile.ZipFile(io.BytesIO(fetch(PY_URL, PY_SHA256))).extractall(py)
    pth = next(f for f in os.listdir(py) if f.endswith("._pth"))
    lines = open(os.path.join(py, pth)).read().splitlines()
    lines = [l for l in lines if l.strip() != "#import site"] + ["Lib\\site-packages", "..\\app", "import site"]
    open(os.path.join(py, pth), "w", newline="\r\n").write("\n".join(lines) + "\n")
    sp = os.path.join(py, "Lib", "site-packages"); os.makedirs(sp)
    pins = {}
    for name, ver, fn in WHEELS:
        blob, sha = pypi_wheel(name, ver, fn); zipfile.ZipFile(io.BytesIO(blob)).extractall(sp); pins[fn] = sha
    app = os.path.join(root, "app")
    for d in APP_DIRS:
        if not os.path.isdir(os.path.join(APP, d)): os.makedirs(os.path.join(app, d)); continue   # belts ship empty
        shutil.copytree(os.path.join(APP, d), os.path.join(app, d), ignore=shutil.ignore_patterns(*SKIP, "*.pyc"))
    for f in ("LICENSE", "README.md", "VERSION"):   # VERSION: the app reads it for upgrades, logs and the page
        if os.path.exists(os.path.join(APP, f)): shutil.copy2(os.path.join(APP, f), os.path.join(app, f))
    open(os.path.join(root, "NOTICE.txt"), "w", newline="\r\n").write(
        "PHD Gatlin. Code: Apache-2.0 (app\\LICENSE).\n\n"
        "Bundled: Python 3.14.11 embeddable package (PSF License, python\\LICENSE.txt); cryptography 50.0.1 (Apache-2.0 or BSD-3-Clause); "
        "cffi 2.1.1 (MIT); pycparser 3.12 (BSD-3-Clause). Their license files are inside python\\Lib\\site-packages.\n\n"
        "Downloaded by the setup wizard on your PC, not included here: llama.cpp (MIT), gpt-oss-20b (Apache-2.0), "
        "EmbeddingGemma 300M (Gemma Terms of Use, https://ai.google.dev/gemma/terms).\n")
    return pins

def wxs(root, version):
    comps, refs, dirs = [], [], {}
    def did(rel):
        return "D_" + hashlib.sha1(rel.encode()).hexdigest()[:16]
    tree = {}
    for dp, dn, fn in os.walk(root):
        dn.sort(); rel = os.path.relpath(dp, root)
        tree[rel] = sorted(fn)
    def render(rel, indent):
        out = []
        for f in tree.get(rel, []):
            p = os.path.normpath(os.path.join(rel, f)); cid = "C_" + hashlib.sha1(p.encode()).hexdigest()[:16]
            guid = str(uuid.uuid5(NS, p)).upper()
            out.append(f'{indent}<Component Id="{cid}" Guid="{guid}" Win64="yes"><File Id="F{cid[1:]}" Source="{os.path.join(os.path.basename(root), p)}" KeyPath="yes"/></Component>')
            refs.append(cid)
        for sub in sorted(k for k in tree if os.path.dirname(k) == (rel if rel != "." else "") and k != rel and k != "."):
            name = os.path.basename(sub)
            out.append(f'{indent}<Directory Id="{did(sub)}" Name="{name}">'); out += render(sub, indent + "  "); out.append(f"{indent}</Directory>")
        return out
    body = "\n".join(render(".", "          "))
    py_file = "F" + ("C_" + hashlib.sha1(os.path.normpath(os.path.join("python", "python.exe")).encode()).hexdigest()[:16])[1:]
    # Upgrade over the top: an older PHD Gatlin may still be running (0.2.0 has no Quit). Before Windows Installer checks
    # files in use, stop ONLY PHD Gatlin's own processes: our launcher script and llama-server under our folders.
    stop_ps = ("-NoProfile -NonInteractive -WindowStyle Hidden -Command &quot;Get-CimInstance Win32_Process | Where-Object { "
               "($$_.CommandLine -like '*\\PHD Gatlin\\app\\windows\\phd_launch.py*') -or "
               "($$_.ExecutablePath -like '*\\PHD Gatlin\\*llama-server.exe') } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force }&quot;")
    pyw = "[INSTALLDIR]python\\pythonw.exe"
    ps = "[System64Folder]WindowsPowerShell\\v1.0\\powershell.exe"
    support_args = "&quot;[INSTALLDIR]app\\windows\\phd_launch.py&quot; --support-zip"
    remove_args = ("-NoProfile -WindowStyle Hidden -Command &quot;Start-Process -Verb RunAs -FilePath '[INSTALLDIR]python\\python.exe' "
                   "-ArgumentList '\\&quot;[INSTALLDIR]app\\windows\\phd_setup.py\\&quot; admin-remove-local'&quot;")
    return f'''<?xml version="1.0" encoding="utf-8"?>
<Wix xmlns="http://schemas.microsoft.com/wix/2006/wi">
  <Product Id="*" Name="PHD Gatlin" Language="1033" Version="{version}" Manufacturer="Indica Independent Media" UpgradeCode="{UPGRADE_CODE}">
    <Package InstallerVersion="500" Compressed="yes" InstallScope="perMachine" Platform="x64" Description="PHD Gatlin: an offline local AI tool for your own computer"/>
    <MajorUpgrade DowngradeErrorMessage="A newer PHD Gatlin is already installed."/>
    <Media Id="1" Cabinet="phd.cab" EmbedCab="yes"/>
    <Condition Message="PHD Gatlin needs the installing person to confirm they are the operator. In a silent install, add OPERATOR_ACCEPTED=1 to confirm: &quot;I am installing PHD Gatlin on my own computer and I am the operator of this installation.&quot;">Installed OR UILevel &gt;= 5 OR OPERATOR_ACCEPTED = "1"</Condition>
    <Property Id="ARPHELPLINK" Value="https://github.com/indicaindependent/phd-gatlin"/>
    <Directory Id="TARGETDIR" Name="SourceDir">
      <Directory Id="ProgramFiles64Folder">
        <Directory Id="INSTALLDIR" Name="PHD Gatlin">
{body}
        </Directory>
      </Directory>
      <Directory Id="ProgramMenuFolder">
        <Directory Id="MenuDir" Name="PHD Gatlin">
          <Component Id="Shortcuts" Guid="{str(uuid.uuid5(NS, 'shortcuts')).upper()}" Win64="yes">
            <Shortcut Id="RunShortcut" Name="PHD Gatlin" Description="An offline local AI tool for your own computer. The first time, this opens setup."
                      Target="{pyw}" Arguments="&quot;[INSTALLDIR]app\\windows\\phd_launch.py&quot;" WorkingDirectory="INSTALLDIR"/>
            <Shortcut Id="RemoveShortcut" Name="PHD Gatlin - remove address and certificate" Description="Undo the phd.home.arpa line and the local certificate (one admin prompt)"
                      Target="{ps}" Arguments="{remove_args}" WorkingDirectory="INSTALLDIR"/>
            <Shortcut Id="SupportShortcut" Name="PHD Gatlin - save log for support" Description="Make a log file you can send for help (no questions, answers or passwords in it)"
                      Target="{pyw}" Arguments="{support_args}" WorkingDirectory="INSTALLDIR"/>
            <RemoveFolder Id="RemoveMenuDir" On="uninstall"/>
            <RegistryValue Root="HKCU" Key="Software\\Indica Independent Media\\PHD Gatlin" Name="installed" Type="integer" Value="1" KeyPath="yes"/>
            <RegistryValue Root="HKCU" Key="Software\\Indica Independent Media\\PHD Gatlin" Name="operator_accepted" Type="string" Value="[OPERATOR_ACCEPTED]"/>
          </Component>
        </Directory>
      </Directory>
    </Directory>
    <!-- An upgrade removes 0.2.0 before installing 0.3.0 (wixl places RemoveExistingProducts early). Files whose version did
         not change would otherwise be counted as present, then deleted with the old product: "amus" copies every file again. -->
    <Property Id="REINSTALLMODE" Value="amus"/>
    <!-- full path and a private (mixed-case) property: nothing on the msiexec line can change which program runs -->
    <CustomAction Id="SetPhdPs" Property="PhdPs" Value="{ps}" Execute="immediate"/>
    <CustomAction Id="StopRunningPHD" Property="PhdPs" ExeCommand="{stop_ps}" Execute="immediate" Return="ignore"/>
    <CustomAction Id="RemoveTrust" Property="PhdPs" ExeCommand="-NoProfile -NonInteractive -WindowStyle Hidden -Command &quot;&amp; '[INSTALLDIR]python\\python.exe' '[INSTALLDIR]app\\windows\\phd_setup.py' admin-remove-all&quot;" Execute="deferred" Impersonate="no" Return="ignore"/>
    <CustomAction Id="FirefoxTrust" Property="PhdPs" ExeCommand="-NoProfile -NonInteractive -WindowStyle Hidden -Command &quot;&amp; '[INSTALLDIR]python\\python.exe' '[INSTALLDIR]app\\windows\\phd_setup.py' firefox-trust&quot;" Execute="deferred" Impersonate="no" Return="ignore"/>
    <InstallExecuteSequence>
      <Custom Action="SetPhdPs" Sequence="2"/>
      <Custom Action="StopRunningPHD" Sequence="3"/>
      <Custom Action="RemoveTrust" Sequence="3490">REMOVE="ALL" AND NOT UPGRADINGPRODUCTCODE</Custom>
      <Custom Action="FirefoxTrust" Sequence="4010">NOT REMOVE</Custom>
    </InstallExecuteSequence>
    <Feature Id="Main" Level="1">
{chr(10).join(f'      <ComponentRef Id="{r}"/>' for r in refs)}
      <ComponentRef Id="Shortcuts"/>
    </Feature>
  </Product>
</Wix>
''', len(refs)

def main():
    a = argparse.ArgumentParser(); a.add_argument("--version", default=open(os.path.join(os.path.dirname(HERE), "VERSION")).read().strip()); a.add_argument("--out", default=os.path.join(HERE, "dist")); o = a.parse_args()
    wixl = shutil.which("wixl") or sys.exit("needs wixl (apt install wixl)")
    work = tempfile.mkdtemp(prefix="phd-msi-"); root = os.path.join(work, "stage"); os.makedirs(root)
    pins = stage(root); x, n = wxs(root, o.version)
    open(os.path.join(work, "phd.wxs"), "w").write(x)
    os.makedirs(o.out, exist_ok=True); msi = os.path.join(o.out, f"PHD-Gatlin-{o.version}-x64.msi")
    subprocess.run([wixl, "-a", "x64", "-o", os.path.abspath(msi), "phd.wxs"], cwd=work, check=True, stderr=subprocess.DEVNULL)
    sha = hashlib.sha256(open(msi, "rb").read()).hexdigest()
    open(msi + ".sha256", "w").write(f"{sha}  {os.path.basename(msi)}\n")
    print(json.dumps({"msi": msi, "bytes": os.path.getsize(msi), "sha256": sha, "files": n, "python_sha256": PY_SHA256, "wheels": pins}, indent=1))
    shutil.rmtree(work, ignore_errors=True)

if __name__ == "__main__":
    main()
