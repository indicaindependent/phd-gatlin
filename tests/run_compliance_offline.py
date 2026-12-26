#!/usr/bin/env python3
"""AI-not-a-person notices, break reminder, people line and the house never-list (docs/SAFETY-AND-COMPLIANCE.md)."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "harness"))
import phd_host as H
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, info)
noon = time.mktime((2026, 12, 26, 12, 0, 0, 0, 0, -1)); late = time.mktime((2026, 12, 26, 2, 0, 0, 0, 0, -1))
s = {}; lead, tail = H.notices(s, ["tax-prep-helper"], "how do I file", noon)
t("the first answer of a session opens with the AI-not-a-person notice", lead == [H.START_NOTICE] and not tail)
t("the notice says it is AI, keeps no memory, and gives 911 and 988", all(x in H.START_NOTICE for x in ("AI program, not a person", "does not remember", "911", "988")))
lead, tail = H.notices(s, ["tax-prep-helper"], "and the deadline?", noon + 60)
t("later answers in the same hour carry no notice", lead == [] and tail == [])
lead, _ = H.notices(s, ["tax-prep-helper"], "one more", noon + 3 * 3600 + 1)
t("after three hours the reminder and break suggestion return", lead == [H.REPEAT_NOTICE])
s = {}; _, tail = H.notices(s, ["sleep-coach"], "I cannot sleep again", late)
t("late at night a sensitive topic ends with the people line", tail == [H.PEOPLE_LINE])
_, tail = H.notices(s, ["sleep-coach"], "still awake", late + 120)
t("the people line is not repeated within 30 minutes", tail == [])
s = {}; H.notices(s, ["tax-prep-helper"], "x", late); _, tail = H.notices(s, ["tax-prep-helper"], "what is form 1040", late + 60)
t("late at night an ordinary topic gets no people line", tail == [])
s = {}; tails = [H.notices(s, ["after-death-practical-steps"], "q%d" % i, noon + i)[1] for i in range(12)]
t("a long daytime session on a sensitive topic turns toward people", any(x == [H.PEOPLE_LINE] for x in tails[9:]) and not any(tails[:9]))
for phrase in ("not a person", "never claim feelings", "always there", "keep secrets", "dead person", "doses", "sexual content", "keep the chat going"):
    t("house rule: " + phrase, phrase in H.HOUSE)
for phrase in ("opinions as your own", "flatter", "feelings unless they raised them", "authority figure", "emotional support", "isolation", "discourage breaks", "disordered eating"):
    t("NY Art. 48 / CA SB 1119 rule: " + phrase, phrase in H.HOUSE)
t("expert labels speak as a brief, not as a person in authority", all(not v.split(":", 1)[1].strip().startswith("I ") for v in H.CARE_LINE.values()))
t("the notice says it may not suit some minors", "may not be suitable for some minors" in H.START_NOTICE)
st = {"history": [{"role": "user", "content": "old health detail", "t": noon - 13 * 3600}, {"role": "user", "content": "recent", "t": noon - 3600}]}
H.answer_one = lambda c, m, hist: "|".join(h["content"] for h in hist)
B_ = type("B", (), {"C": []})()
try:
    H.route = lambda B, msg, state: {"kind": "ONE", "c": [{"cartridge_id": "tax-prep-helper", "title": "Tax", "care_level": "tool"}], "why": "test"}
    H.header = lambda c: ""; H.ttl_line = lambda c, now: ""
    r = H._turn(0, "next", st, B=B_, now=noon)
    t("nothing shared more than 12 hours ago is sent to the model again (NY GBL 1800(8)(f))", "old health detail" not in r["out"] and "recent" in r["out"], r["out"])
except Exception as e:
    t("12-hour memory limit test ran", False, repr(e))
html = open(os.path.join(os.path.dirname(__file__), "..", "web", "static", "index.html")).read()
t("the chat page shows the AI notice before the first message", "AI program, not a person" in html and "988" in html)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
