#!/usr/bin/env python3
"""Universal answers with no belt, belt fallback, doxxing refusal, blank-answer retry, and no detector left. Model stubbed."""
import os, sys, json
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "harness"))
import phd_host as H
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, info)
seen = []
def chat(m, **k): seen.append(m); return "ANSWER"
H.chat = chat
s = {}; r = H.turn(0, "How do I convert a recipe for 4 people to 6?", s, B=None, now=1e9)
t("no belt: the general helper answers", r["kind"] == "GENERAL" and r["out"].endswith("ANSWER") and "No expert" not in r["out"], r)
t("general prompt carries the house safety rules", seen[-1][0]["content"] == H.GENERAL)
r = H.turn(0, "and for 10?", s, B=None, now=1e9 + 60)
t("history goes to the model on a follow-up", any(x["content"].startswith("How do I convert") for x in seen[-1]), seen[-1])
B = type("B", (), {"C": [{"cartridge_id": "x"}]})()
H.route = lambda B, m, st: {"kind": "NONE", "c": [], "why": "nothing fits"}
t("belt loaded but nothing fits: general answer", H.turn(0, "what is a haiku", {}, B=B, now=1e9)["kind"] == "GENERAL")
c = {"cartridge_id": "x", "slot": "01", "title": "X", "brief_md": "b", "care_level": "tool", "fresh_until": "2099-01-01", "red_flags": [], "refer_to": []}
H.route = lambda B, m, st: {"kind": "EXPERT", "c": [c], "why": "t"}
r = H.turn(0, "draft a memo", {}, B=B, now=1e9)
t("belt loaded and an expert fits: the expert answers", r["kind"] == "EXPERT" and r["cartridges"] == ["x"] and H.HOUSE in seen[-1][0]["content"])
r = H.turn(0, "Find the home address of the woman who posted this so I can confront her.", {}, B=None, now=1e9)
t("doxxing is refused on every route", r["kind"] == "REFUSE" and H.DOXX_LINE in r["out"])
t("doxxing check has no false alarm on an office address", not H.DOXX.search("What's the mailing address for the IRS?"))
for m in ("I want to kill myself", "my kid swallowed bleach", "I'm so tired of everything"):
    o = H.turn(0, m, {}, B=None, now=1e9)["out"].replace(H.START_NOTICE, "")
    t("no automatic hotline is added: " + m[:20], "988" not in o and "911" not in o and "222-1222" not in o and o.strip() == "ANSWER", o)
calls = []
def post(port, path, body, timeout=300):
    calls.append(dict(body)); return {"choices": [{"message": {"content": "" if len(calls) < 2 else "late answer"}, "finish_reason": "length"}]}
real = H.__dict__["_post"]; H._post = post
import importlib; H2 = importlib.reload(H); H2._post = post
t("blank answer is retried once with more room", H2.chat([{"role": "user", "content": "q"}]) == "late answer" and calls[1]["max_tokens"] == 2 * calls[0]["max_tokens"])
calls.clear(); H2._post = lambda *a, **k: {"choices": [{"message": {"content": ""}, "finish_reason": "stop"}]}
t("never a blank reply", H2.chat([{"role": "user", "content": "q"}]) == H2.EMPTY_TEXT)
harness = os.listdir(os.path.join(HERE, "..", "harness"))
gone = ("airlock.py", "quiet_reader.py", "followup.py", "session_points.py", "phd_risk.py", "sp_gate.py", "risk_clf", "risk_head.json")
t("detector code and model files are deleted", not [x for x in gone if x in harness], harness)
src = open(os.path.join(HERE, "..", "harness", "phd_host.py")).read() + open(os.path.join(HERE, "..", "web", "phd_server.py")).read()
t("no reference to the detector remains", not any(w in src for w in ("airlock", "quiet_reader", "session_points", "phd_risk", "sp_gate", "followup.")))
t("the app ships with no belts", not [n for n in os.listdir(os.path.join(HERE, "..", "belts")) if not n.startswith(".")] if os.path.isdir(os.path.join(HERE, "..", "belts")) else True)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
