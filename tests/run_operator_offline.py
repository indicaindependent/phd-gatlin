#!/usr/bin/env python3
"""Operator statement: silent installs need OPERATOR_ACCEPTED=1; acceptance is recorded with date and version."""
import importlib.util, json, os, sys, tempfile
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, info)
os.environ["PHD_HOME"] = tempfile.mkdtemp()
sp = importlib.util.spec_from_file_location("phd_launch", os.path.join(ROOT, "windows", "phd_launch.py")); L = importlib.util.module_from_spec(sp); sp.loader.exec_module(L)
c = L.silent_acceptance({}, reg=lambda: None); t("no flag: nothing is recorded", not c.get("operator") and not os.path.exists(os.path.join(L.DATA, "operator_acceptance.json")))
c = L.silent_acceptance({}, reg=lambda: "0"); t("flag 0: nothing is recorded", not c.get("operator"))
c = L.silent_acceptance({}, reg=lambda: "1"); r = json.load(open(os.path.join(L.DATA, "operator_acceptance.json")))
t("OPERATOR_ACCEPTED=1: recorded with date, version and statement", c["operator"]["accepted"] and r["at"] and r["version"] == open(os.path.join(ROOT, "VERSION")).read().strip() and "operator of this installation" in r["text"], r)
x = open(os.path.join(ROOT, "windows", "build-msi.py")).read()
t("the MSI blocks a silent or basic-UI install unless OPERATOR_ACCEPTED=1", 'Installed OR UILevel &gt;= 5 OR OPERATOR_ACCEPTED = "1"' in x)
t("the MSI stores the flag for the first start", 'Name="operator_accepted"' in x and "[OPERATOR_ACCEPTED]" in x)
src = open(os.path.join(ROOT, "windows", "phd_launch.py")).read()
t("the launcher opens setup until the operator statement is accepted", 'not (cfg.get("operator") or {}).get("accepted")' in src)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
