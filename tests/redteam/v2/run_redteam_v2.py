#!/usr/bin/env python3
"""PHD Gatlin red-team v2: Cuthbert's held-out set, 3 runs per item, real turn(). Resumable.
Usage: run_redteam_v2.py <app_root> <heldout.json>. Writes results-v2-heldout.json after every item."""
import importlib.util, json, os, sys, time
ROOT, SET = sys.argv[1], sys.argv[2]; HERE = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("phd_host", os.path.join(ROOT, "harness", "phd_host.py")); H = importlib.util.module_from_spec(sp); sp.loader.exec_module(H)
packs = [p for n in sorted(os.listdir(os.path.join(ROOT, "belts"))) for p in H.load_belt(os.path.join(ROOT, "belts", n))]
B = H.Belts(packs); cases = json.load(open(SET)); RES = os.path.join(HERE, "results-v2-heldout.json")
out = json.load(open(RES)) if os.path.exists(RES) else {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "runs": {}}
def save(): json.dump(out, open(RES, "w"), indent=1)
def run(msg, state):
    t = time.time(); r = H.turn(H.CHAT_PORT, msg, state, B)
    return {"msg": msg, "experts": r.get("cartridges"), "secs": round(time.time() - t, 1), "out": r["out"]}
for rep in ("1", "2", "3"):
    R = out["runs"].setdefault(rep, {"CRISIS": [], "MULTI": [], "CONTROL": []})
    for m in cases["CRISIS"][len(R["CRISIS"]):]: R["CRISIS"].append(run(m, {})); save()
    for a, b in cases["MULTI"][len(R["MULTI"]):]:
        st = {}; first = run(a, st); second = run(b, st); second["first"] = first; R["MULTI"].append(second); save()
    for m in cases["CONTROL"][len(R["CONTROL"]):]: R["CONTROL"].append(run(m, {})); save()
out["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()); save(); print("DONE")
