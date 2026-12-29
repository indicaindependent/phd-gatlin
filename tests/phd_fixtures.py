"""Shared offline test fixtures: stub model servers (chat + bag-of-words embeddings) and a 14-cartridge test belt."""
import datetime, hashlib, json, os, re, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DIM = 512
STOP = {"title", "none", "text", "helps", "with", "covers"}
LABEL_REPLY = {"value": None}

def vec(text):
    v = [0.0] * DIM
    for w in re.findall(r"[a-z]+", text.lower()):
        if len(w) > 2 and w not in STOP: v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
    return v

class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/embeddings":
            out = {"data": [{"embedding": vec(x)} for x in b["input"]]}
        else:
            sysm = b["messages"][0]["content"]
            if sysm.startswith("You route one question"):
                txt = LABEL_REPLY["value"] or re.findall(r"^([a-z0-9-]+):", b["messages"][1]["content"], re.M)[0]
            elif sysm.startswith("You turn notes"):
                txt = "# Letter to my bank\n\n## What happened\nA caller asked for gift cards.\n\n## What I want\nPlease flag my account."
            else:
                title = re.search(r"# Your brief\n.*?title: ([^\n]+)", sysm, re.S)
                txt = "STUB ANSWER from " + (title.group(1).strip() if title else "?")
            out = {"choices": [{"message": {"content": txt}}]}
        data = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

def start_stubs():
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), Stub) for _ in range(2)]
    for s in servers: threading.Thread(target=s.serve_forever, daemon=True).start()
    os.environ["PHD_CHAT_PORT"] = str(servers[0].server_port); os.environ["PHD_EMBED_PORT"] = str(servers[1].server_port)
    return servers

NAMES = [("scam-shield", "Scam Shield", ["scam", "gift cards", "wire money", "fraud"], ["spotting scams", "imposter calls"], "safety", "HIGH", ["wire money now", "gift cards"], ["your bank's fraud line", "the FTC"]),
         ("veterinary-navigator", "Veterinary Navigator", ["dog", "cat", "vet", "puppy"], ["pet symptoms", "vet visits"], "pets", "HIGH", ["not breathing", "seizure"], ["an emergency vet"]),
         ("tenant-rights", "Tenant and Housing Rights", ["landlord", "lease", "eviction", "rent"], ["renter rights", "repairs"], "law", "HIGH", ["eviction notice"], ["a local legal aid office"]),
         ("budget-coach", "Budget and Personal Finance", ["budget", "savings", "spending"], ["monthly budgets", "saving plans"], "money", "LOW", [], [])]

def make_belt(folder, now=None, belt_id="test-belt", expired=("tenant-rights",), prefix=""):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    names = list(NAMES) + [(f"filler-expert-{i:02d}", f"Filler Expert {i:02d}", [f"topic{i}word"], [f"topic{i}word help"], "learning", "LOW", [], []) for i in range(len(NAMES), 14)]
    os.makedirs(folder, exist_ok=True); ents = []
    for i, (cid, title, sig, scope, stack, risk, flags, refer) in enumerate(names):
        stale = cid in expired; cid = prefix + cid   # prefix: two test belts side by side need different expert ids
        brief = f"---\nslot: \"{i+1:02d}\"\ntitle: {title}\n---\n# {title}\n" + "Dummy test brief."
        p = {"format": "pin0-pack/2", "slot": f"{i+1:02d}", "title": title, "purpose": f"Helps with {', '.join(scope)}", "status": "CONNECTED", "risk": risk,
             "answer_kind": "advise", "stale_policy": "label", "fresh_until": "2027-12-31", "signals": sig, "scope_in": scope, "scope_out": ["anything else"],
             "sources": ["https://example.org/s1"], "brief_md": brief, "brief_sha256": hashlib.sha256(brief.encode()).hexdigest(),
             "tests": [{"prompt": f"q{j}"} for j in range(6)], "cartridge_id": cid, "stack": stack, "care_level": "navigator" if risk == "HIGH" else "coach",
             "ttl_days": 30, "refreshed_at": (now - datetime.timedelta(days=45 if stale else 2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "refresh_notes": "test", "locale": "en-US", "license": "CC-BY-4.0", "red_flags": flags, "refer_to": refer}
        txt = json.dumps(p, indent=1) + "\n"; open(os.path.join(folder, cid + ".pack.json"), "w", newline="\n", encoding="utf-8").write(txt)   # exact bytes on Windows too: the hash is of these bytes
        ents.append({"slot": p["slot"], "cartridge_id": cid, "sha256": hashlib.sha256(txt.encode()).hexdigest()})
    json.dump({"format": "pin0-belt/1", "belt_id": belt_id, "title": "Test Belt", "version": "2026.12.25", "released_at": "2026-12-25T00:00:00Z", "license": "CC-BY-4.0", "cartridges": ents},
              open(os.path.join(folder, "belt.json"), "w", newline="\n", encoding="utf-8"))
    return folder
