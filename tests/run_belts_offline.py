#!/usr/bin/env python3
"""PHD Gatlin ships with NO expert belts: no packs, belts or brief text anywhere in the shipped tree."""
import os, sys
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
hits = [os.path.join(d, f) for d, _, fs in os.walk(ROOT) for f in fs if f.endswith((".pack.json", "belt.json")) or (f.endswith(".md") and "brief" in f.lower())]
print("PASS no packs, belts or briefs are shipped" if not hits else "FAIL shipped packs: " + ", ".join(hits[:5]))
print(f"{0 if hits else 1}/1 passed"); sys.exit(1 if hits else 0)
