#!/usr/bin/env python3
"""Every shipped belt loads with all hashes matching, its test questions name experts, and every red-flag test
produces a safety line. No model needed."""
import importlib.util, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sp = importlib.util.spec_from_file_location("phd_host", os.path.join(ROOT, "harness", "phd_host.py")); H = importlib.util.module_from_spec(sp); sp.loader.exec_module(H)
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])
for n in sorted(os.listdir(os.path.join(ROOT, "belts"))):
    packs = H.load_belt(os.path.join(ROOT, "belts", n)); t(n + " loads 14 experts", len(packs) == 14)
    for c in packs:
        t(c["cartridge_id"] + " has tests", len(c.get("tests", [])) >= 1)
        t(c["cartridge_id"] + " brief hash", H._sha(c["brief_md"].encode()) == c["brief_sha256"])
        if c["risk"] == "HIGH": t(c["cartridge_id"] + " HIGH has red_flags and refer_to", c.get("red_flags") and c.get("refer_to"))
        for f in c.get("red_flags", []): t(c["cartridge_id"] + " red flag fires: " + f, H.red_flag_lines(c, f"help, {f} right now"))
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
