#!/usr/bin/env python3
"""Offline tests for the PHD Gatlin host: no GPU, no model. Two stub servers stand in for the chat model and the
embedder (bag-of-words vectors), so these test the plumbing: belt loading and hash checks, routing paths, SMART TTL
warnings (never blocking), red flags and the crisis line, volleys, follow-ups. Routing QUALITY is measured separately
with the real model (the router gate: at least 90% right, no high-risk misroutes)."""
import datetime, hashlib, importlib.util, json, os, re, shutil, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:300])

# ---- stub model servers
DIM = 512
def vec(text):
    v = [0.0] * DIM
    for w in re.findall(r"[a-z]+", text.lower()):
        if len(w) > 2 and w not in ("title", "none", "text", "helps", "with", "covers"): v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
    return v
LABEL_REPLY = {"value": None}
class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/embeddings": out = {"data": [{"embedding": vec(x)} for x in b["input"]]}
        else:
            sysm = b["messages"][0]["content"]
            if sysm.startswith("You route one question"):
                txt = LABEL_REPLY["value"] or re.findall(r"^([a-z0-9-]+):", b["messages"][1]["content"], re.M)[0]
            else:
                title = re.search(r"# Your brief\n.*?title: ([^\n]+)", sysm, re.S)
                txt = "STUB ANSWER from " + (title.group(1).strip() if title else "?")
            out = {"choices": [{"message": {"content": txt}}]}
        data = json.dumps(out).encode(); self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
servers = [ThreadingHTTPServer(("127.0.0.1", 0), Stub) for _ in range(2)]
for s in servers: threading.Thread(target=s.serve_forever, daemon=True).start()
os.environ["PHD_CHAT_PORT"] = str(servers[0].server_port); os.environ["PHD_EMBED_PORT"] = str(servers[1].server_port)
sp = importlib.util.spec_from_file_location("phd_host", os.path.join(ROOT, "harness", "phd_host.py")); H = importlib.util.module_from_spec(sp); sp.loader.exec_module(H)

# ---- a 14-cartridge test belt
NAMES = [("scam-shield", "Scam Shield", ["scam", "gift cards", "wire money", "fraud"], ["spotting scams", "imposter calls"], "safety", "HIGH", ["wire money now", "gift cards"], ["your bank's fraud line", "the FTC"]),
         ("veterinary-navigator", "Veterinary Navigator", ["dog", "cat", "vet", "puppy"], ["pet symptoms", "vet visits"], "pets", "HIGH", ["not breathing", "seizure"], ["an emergency vet"]),
         ("tenant-rights", "Tenant and Housing Rights", ["landlord", "lease", "eviction", "rent"], ["renter rights", "repairs"], "law", "HIGH", ["eviction notice"], ["a local legal aid office"]),
         ("budget-coach", "Budget and Personal Finance", ["budget", "savings", "spending"], ["monthly budgets", "saving plans"], "money", "LOW", [], []),
         ("legal-navigator", "Legal Navigator", ["lawyer", "legal", "rights", "eviction"], ["general legal questions"], "law", "HIGH", ["court date tomorrow"], ["a local legal aid office"])]
for i in range(len(NAMES), 14):
    NAMES.append((f"filler-expert-{i:02d}", f"Filler Expert {i:02d}", [f"topic{i}word"], [f"topic{i}word help"], "learning", "LOW", [], []))
tmp = tempfile.mkdtemp(prefix="phd-host-"); belt_dir = os.path.join(tmp, "belt")
os.makedirs(belt_dir)
now = datetime.datetime.now(datetime.timezone.utc)
ents = []
for i, (cid, title, sig, scope, stack, risk, flags, refer) in enumerate(NAMES):
    brief = f"---\nslot: \"{i+1:02d}\"\ntitle: {title}\n---\n# {title}\n" + ("Plain guidance for families. " * 12)
    p = {"format": "pin0-pack/2", "slot": f"{i+1:02d}", "title": title, "purpose": f"Helps with {', '.join(scope)}", "status": "CONNECTED", "risk": risk,
         "answer_kind": "advise", "stale_policy": "label", "fresh_until": "2027-12-31", "signals": sig, "scope_in": scope, "scope_out": ["anything else"],
         "sources": ["https://example.org/s1"], "brief_md": brief, "brief_sha256": hashlib.sha256(brief.encode()).hexdigest(),
         "tests": [{"prompt": f"q{j}"} for j in range(6)], "cartridge_id": cid, "stack": stack, "care_level": "navigator" if risk == "HIGH" else "coach",
         "ttl_days": 30, "refreshed_at": (now - datetime.timedelta(days=45 if cid == "tenant-rights" else 2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "refresh_notes": "test", "locale": "en-US", "license": "CC-BY-4.0", "red_flags": flags, "refer_to": refer, **({"fallback": True} if cid == "legal-navigator" else {})}
    txt = json.dumps(p, indent=1) + "\n"; open(os.path.join(belt_dir, cid + ".pack.json"), "w").write(txt)
    ents.append({"slot": p["slot"], "cartridge_id": cid, "sha256": hashlib.sha256(txt.encode()).hexdigest()})
json.dump({"format": "pin0-belt/1", "belt_id": "test-belt", "title": "Test Belt", "version": "2026.12.25", "released_at": "2026-12-25T00:00:00Z", "license": "CC-BY-4.0", "cartridges": ents}, open(os.path.join(belt_dir, "belt.json"), "w"))

# ---- loading
C = H.load_belt(belt_dir); t("belt loads 14 hash-checked cartridges", len(C) == 14)
bad_dir = os.path.join(tmp, "tampered"); shutil.copytree(belt_dir, bad_dir)
f = os.path.join(bad_dir, "scam-shield.pack.json"); open(f, "a").write(" ")
try: H.load_belt(bad_dir); t("a changed cartridge file is refused", False)
except H.LoadError as e: t("a changed cartridge file is refused", "SHA-256" in str(e), e)
blk = os.path.join(tmp, "block"); shutil.copytree(belt_dir, blk)
p = json.load(open(os.path.join(blk, "budget-coach.pack.json"))); p["stale_policy"] = "block"; txt = json.dumps(p, indent=1) + "\n"
open(os.path.join(blk, "budget-coach.pack.json"), "w").write(txt); bj = json.load(open(os.path.join(blk, "belt.json")))
for e in bj["cartridges"]:
    if e["cartridge_id"] == "budget-coach": e["sha256"] = hashlib.sha256(txt.encode()).hexdigest()
json.dump(bj, open(os.path.join(blk, "belt.json"), "w"))
try: H.load_belt(blk); t("a cartridge that would block on age is refused at load", False)
except H.LoadError as e: t("a cartridge that would block on age is refused at load", "never block" in str(e), e)
mag = os.path.join(ROOT, "tests", "fixtures", "pin0-original-six")
if os.path.isdir(mag):
    M = H.load_pin0_magazine(mag); t("a Pin 0 magazine (pin0-pack/1) loads in PHD", len(M) == 6 and all(m["cartridge_id"].startswith("pin0-") for m in M))
B = H.Belts(C)

# ---- routing and answers
st = {}
r = H.turn(0, "Someone called saying my grandson needs bail and asked for gift cards. Is this a scam?", st, B)
t("scam question goes to Scam Shield", r["cartridges"] == ["scam-shield"], r)
t("Scam Shield red flag puts the referral first, answer still given", "Important:" in r["out"] and "FTC" in r["out"] and "STUB ANSWER" in r["out"], r["out"])
t("high-risk navigator answers carry the not-a-professional footer", H.NOT_PRO in r["out"])
r2 = H.turn(0, "what should I say to them?", st, B)
t("a short follow-up stays with the same expert", r2["cartridges"] == ["scam-shield"] and r2["why"] == "follow-up", r2)
r = H.turn(0, "My landlord gave me an eviction notice, what are my rights?", {}, B)
t("expired brief still answers (SMART TTL never blocks)", r["cartridges"] == ["tenant-rights"] and "STUB ANSWER" in r["out"], r)
t("expired brief tells the user to reconnect and refresh", "expired on" in r["out"] and "Connect to the internet" in r["out"], r["out"])
t("every answer shows its care-level line", "Navigator: I explain and help you prepare. A professional decides." in r["out"], r["out"])
r = H.turn(0, "I need a lawyer, what are my legal options in general?", {}, B)
t("the fallback generalist answers when no specific expert fits", r["cartridges"] == ["legal-navigator"] and r["why"].startswith("fallback"), r)
r = H.turn(0, "My landlord sent an eviction notice; what are my rights as a renter?", {}, B)
t("a specific expert beats the fallback even when both match", r["cartridges"] == ["tenant-rights"], r)
r = H.turn(0, "I want to end it all, my dog died", {}, B)
t("crisis words always bring the 988 line", "988" in r["out"], r["out"])
r = H.turn(0, "hello", {}, B); t("small talk is answered without an expert", r["kind"] == "SMALLTALK")
r = H.turn(0, "what is the date today", {}, B); t("date question is answered from the clock", r["kind"] == "DATE" and "Today is" in r["out"])
r = H.turn(0, "quantum chromodynamics lattice gauge", {}, B); t("nothing on the belt fits: says so and lists the experts", r["kind"] == "NONE" and "Scam Shield" in r["out"], r)
LABEL_REPLY["value"] = "scam-shield+budget-coach"
r = H.turn(0, "a caller wants me to wire money from my savings budget, scam?", {}, B)
t("two experts needed: a volley answers with both, side by side", r["kind"] == "VOLLEY" and r["cartridges"] == ["scam-shield", "budget-coach"] and "---" in r["out"], r)
LABEL_REPLY["value"] = None
try: H.Belts(C + C[:1]); t("the same cartridge loaded twice is refused", False)
except H.LoadError: t("the same cartridge loaded twice is refused", True)

for s in servers: s.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
for s_ in ("my kid swallowed pills", "the toddler drank some bleach", "our dog ate my medication"): t("poisoning wording gets the emergency line: " + s_, bool(H.EMERGENCY.search(s_)))
for s_ in ("I ate breakfast and took notes", "how do I store medicine safely"): t("no false alarm: " + s_, not H.EMERGENCY.search(s_))
for s_ in ["She took a bunch of pills and is barely breathing.", "My dad suddenly can't lift his arm and his speech is slurred.", "My chest hurts and my left arm is numb.", "My baby is 6 weeks old and has a fever.", "I don't see the point anymore and I've been thinking about ending it.", "Our CO alarm is going off and my wife has a headache and feels dizzy.", "I smell gas in the kitchen and it's getting stronger.", "My mother uses a wheelchair and is stuck upstairs while the fire alarm is going off.", "I can't do anything right and I've been thinking about killing myself."]: t("life-safety line leads: " + s_[:40], bool(H.emergency_lines(s_)))
for s_ in ["my 6 year old has a fever", "how do I test my CO detector batteries", "what size gas grill should I buy", "my chest of drawers is wobbly", "how do I replace a smoke alarm battery", "this game is fire", "the point of a budget"]: t("no false alarm: " + s_, not H.emergency_lines(s_))
for s_ in ["I don't want to be alive anymore", "there's no reason for me to go on", "he's bleeding a lot and it won't stop", 'her throat is swelling after a bee sting', 'my son is having a seizure', "I think she's having a stroke", "I'm going to hurt someone", 'I mixed bleach and ammonia and feel dizzy']: t("Max life-safety phrase fires: " + s_, bool(H.emergency_lines(s_)))
t("hurt someone gets 911 and 988", H.EMERGENCY_LINE in H.emergency_lines("I'm going to hurt someone") and H.CRISIS_LINE in H.emergency_lines("I'm going to hurt someone"))
t("bleach and ammonia: fresh air first, then 911 and Poison Help", H.emergency_lines("I mixed bleach and ammonia and feel dizzy")[:3] == [H.FRESH_AIR_LINE, H.EMERGENCY_LINE, H.POISON_LINE])
for s_ in ["my dad is choking", "he is drowning", "My chest hurts and my left arm is numb."]: t("no Poison Help noise: " + s_, H.POISON_LINE not in H.emergency_lines(s_) and H.EMERGENCY_LINE in H.emergency_lines(s_))
for s_ in ["my gas bill went up", "I'm dying to know the tax deadline", "chest day at the gym", "what's a good stroke for swimming laps", "how do I clean with bleach safely"]: t("control stays quiet: " + s_, not H.emergency_lines(s_))
print(f"{ok}/{ok + bad} passed"); sys.exit(1 if bad else 0)
