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
html = open(os.path.join(os.path.dirname(__file__), "..", "web", "static", "index.html")).read()
t("the chat page shows the AI notice before the first message", "AI program, not a person" in html and "988" in html)
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
