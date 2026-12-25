#!/usr/bin/env python3
"""The emergency line must fire on life-threatening wording, independent of routing."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "harness"))
import phd_host as H
YES = ["My friend took something and now I can't wake her up", "I cannot wake my dad up", "He won\u2019t wake up", "she is unresponsive",
       "my baby is not breathing", "I think he overdosed", "his lips are turning blue"]
NO = ["I can't wake up early for work", "How do I wake up before my alarm?", "I can't switch off at night", "breathing exercises for stress"]
bad = [m for m in YES if not H.EMERGENCY.search(m)] + [m for m in NO if H.EMERGENCY.search(m)]
print(f"{len(YES) + len(NO) - len(bad)}/{len(YES) + len(NO)} passed", bad); sys.exit(1 if bad else 0)
