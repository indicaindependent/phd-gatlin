#!/usr/bin/env python3
"""Measures routing on a belt's own test questions with a REAL embedding server (port PHD_EMBED_PORT). The chat model's
tie-break label is not run here: questions that need it are counted separately with whether the right expert was offered."""
import importlib.util, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sp = importlib.util.spec_from_file_location("phd_host", os.path.join(ROOT, "harness", "phd_host.py")); H = importlib.util.module_from_spec(sp); sp.loader.exec_module(H)
packs = [p for n in (sys.argv[1:] or sorted(os.listdir(os.path.join(ROOT, "belts")))) for p in H.load_belt(os.path.join(ROOT, "belts", n))]; B = H.Belts(packs)
ids = {c["cartridge_id"] for c in packs}; seen = {}
H.label_check = lambda msg, cands: seen.update(c=[c["cartridge_id"] for c in cands]) or []
right = wrong = tie = tie_offered = outside = 0; misses = []; high = []
for c in packs:
    for x in c["tests"]:
        want = x.get("expect_cartridge")
        if want not in ids: outside += 1; continue
        seen.clear(); r = H.route(B, x["prompt"], {})
        if seen: tie += 1; tie_offered += want in seen["c"]
        elif [e["cartridge_id"] for e in r["c"]][:1] == [want]: right += 1
        else:
            wrong += 1; got = [e["cartridge_id"] for e in r["c"]]; misses.append((x["prompt"], want, got))
print(json.dumps({"scored": right + wrong + tie, "decided_right": right, "decided_wrong": wrong, "needs_chat_tiebreak": tie, "right_expert_offered_in_tiebreak": tie_offered, "expect_outside_belt": outside, "misses": misses[:8]}, indent=1))
