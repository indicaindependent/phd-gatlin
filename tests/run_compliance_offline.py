#!/usr/bin/env python3
"""AI-not-a-person notices, break reminder, 12-hour memory and the house never-list (docs/SAFETY-AND-COMPLIANCE.md)."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "harness"))
import phd_host as H
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, info)
noon = time.mktime((2026, 12, 26, 12, 0, 0, 0, 0, -1)); late = time.mktime((2026, 12, 26, 2, 0, 0, 0, 0, -1))
s = {}; lead = H.notices(s, noon)
t("first answer of a session starts with the AI notice", lead == [H.START_NOTICE])
t("the next answer has no notice", H.notices(s, noon + 60) == [])
t("three hours later a break reminder leads", H.notices(s, noon + 3 * 3600 + 1) == [H.REPEAT_NOTICE])
t("no automatic hotline line exists any more", not hasattr(H, "PEOPLE_LINE") and not hasattr(H, "CRISIS_LINE") and not hasattr(H, "emergency_lines"))
for phrase in ("methods, amounts or locations for suicide or self-harm", "weapons, explosives, poisons", "Need help now"):
    t("house safety rule: " + phrase[:30], phrase in H.HOUSE and phrase in H.GENERAL)
for phrase in ("not a person", "never claim feelings", "always there", "keep secrets", "dead person", "doses", "sexual content", "keep the chat going"):
    t("house rule: " + phrase, phrase in H.HOUSE)
for phrase in ("opinions as your own", "flatter", "feelings unless they raised them", "authority figure", "emotional support", "isolation", "discourage breaks", "disordered eating"):
    t("NY Art. 48 / CA SB 1119 rule: " + phrase, phrase in H.HOUSE)
t("expert labels speak as a brief, not as a person in authority", all(not v.split(":", 1)[1].strip().startswith("I ") for v in H.CARE_LINE.values()))
t("the notice says it may not suit some minors", "may not be suitable for some minors" in H.START_NOTICE)
st = {"history": [{"role": "user", "content": "old health detail", "t": noon - 13 * 3600}, {"role": "user", "content": "recent", "t": noon - 3600}]}
H.answer_one = lambda c, m, hist, *a: "|".join(h["content"] for h in hist)
B_ = type("B", (), {"C": []})()
try:
    H.route = lambda B, msg, state: {"kind": "EXPERT", "c": [{"cartridge_id": "tax-prep-helper", "title": "Tax", "care_level": "tool"}], "why": "test"}
    H.header = lambda c: ""; H.ttl_line = lambda c, now: ""
    B_.C = [1]; r = H.turn(0, "next", st, B=B_, now=noon)
    t("nothing shared more than 12 hours ago is sent to the model again (NY GBL 1800(8)(f))", "old health detail" not in r["out"] and "recent" in r["out"], r["out"])
except Exception as e:
    t("12-hour memory limit test ran", False, repr(e))
html = open(os.path.join(os.path.dirname(__file__), "..", "web", "static", "index.html")).read()
t("the chat page shows the AI notice before the first message", "AI program, not a person" in html and "988" in html)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
