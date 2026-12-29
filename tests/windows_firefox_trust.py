#!/usr/bin/env python3
"""Real Firefox on the Windows runner (headless, fresh profile, via Selenium): does it trust https://phd.home.arpa after setup
and the 0.3.0 installer? Selenium refuses an untrusted certificate by default, so loading the page proves trust.
Also records what happens with the trailing-dot address (phd.home.arpa.)."""
import sys
from selenium import webdriver
from selenium.webdriver.firefox.options import Options
o = Options(); o.add_argument("-headless")
d = webdriver.Firefox(options=o); ok = False
try:
    d.set_page_load_timeout(60)
    try:
        d.get("https://phd.home.arpa/"); ok = "PHD Gatlin" in d.title
        print("PASS" if ok else "FAIL", "Firefox opens https://phd.home.arpa/ as a trusted site", "| title:", d.title, flush=True)
    except Exception as e:
        print("FAIL Firefox opens https://phd.home.arpa/ as a trusted site |", type(e).__name__, str(e)[:300], flush=True)
    try:
        d.get("https://phd.home.arpa./"); print("INFO trailing-dot address ends at:", d.current_url, flush=True)
    except Exception as e:
        print("INFO trailing-dot address:", type(e).__name__, str(e)[:200], flush=True)
finally:
    d.quit()
sys.exit(0 if ok else 1)
