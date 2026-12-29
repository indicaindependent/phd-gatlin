#!/usr/bin/env python3
"""Offline tests for 0.4.0: live answers, Stop, the length notice, asking one expert, switching belts, the belt window,
saved belt vectors, the model-server key and the loading page. The model is a small stand-in that streams like llama-server."""
import hashlib, http.client, json, os, shutil, ssl, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
for p in (HERE, os.path.join(ROOT, "web"), os.path.join(ROOT, "harness"), os.path.join(ROOT, "windows")): sys.path.insert(0, p)
HOME = tempfile.mkdtemp(prefix="phd-live-"); os.environ["PHD_HOME"] = HOME; os.environ.pop("PHD_REQUIRE_EMBED", None)
import phd_fixtures as F
SEEN = {"auth": [], "effort": [], "embeds": 0, "stopped": 0}; MODE = {"fin": "stop", "slow": 0}
class S(F.Stub):
    def do_POST(self):
        SEEN["auth"].append(self.headers.get("Authorization"))
        if self.path == "/v1/embeddings": SEEN["embeds"] += 1; return super().do_POST()
        n = int(self.headers["Content-Length"]); raw = self.rfile.read(n); b = json.loads(raw)
        if not b.get("stream"):
            import io; self.rfile = io.BytesIO(raw); return super().do_POST()
        SEEN["effort"].append((b.get("chat_template_kwargs") or {}).get("reasoning_effort"))
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        def ev(o): self.wfile.write(b"data: " + json.dumps(o).encode() + b"\n\n"); self.wfile.flush()
        try:
            for k in (0, 50, 100): ev({"choices": [{"delta": {"content": None}}], "prompt_progress": {"total": 100, "cache": 0, "processed": k}}); time.sleep(MODE["slow"])
            ev({"choices": [{"delta": {"reasoning_content": "hidden thought"}}]}); time.sleep(MODE["slow"])
            for w in ("Hello ", "there. ", "**Done**"): ev({"choices": [{"delta": {"content": w}}]}); time.sleep(MODE["slow"])
            for _ in range(int(MODE.get("long", 0))): ev({"choices": [{"delta": {"content": "more "}}]}); time.sleep(0.02)
            ev({"choices": [{"delta": {}, "finish_reason": MODE["fin"]}], "timings": {"prompt_n": 100, "cache_n": 7, "predicted_n": 9}}); self.wfile.write(b"data: [DONE]\n\n")
        except OSError: SEEN["stopped"] += 1
F.Stub = S; F.start_stubs(); os.environ["LLAMA_API_KEY"] = "k" * 32
import phd_server as W
ok = bad = 0
def t(name, cond, info=""):
    global ok, bad
    if cond: ok += 1; print("PASS", name)
    else: bad += 1; print("FAIL", name, "|", str(info)[:400])
def second_belt(bid, prefix):
    src, d = os.path.join(HOME, "belts", "one-belt"), os.path.join(HOME, "belts", bid); os.makedirs(d); m = json.load(open(os.path.join(src, "belt.json"))); m["belt_id"] = bid
    for e in m["cartridges"]:
        p = json.load(open(os.path.join(src, e["cartridge_id"] + ".pack.json"))); p["cartridge_id"] = e["cartridge_id"] = prefix + e["cartridge_id"]; raw = json.dumps(p).encode()
        open(os.path.join(d, e["cartridge_id"] + ".pack.json"), "wb").write(raw); e["sha256"] = hashlib.sha256(raw).hexdigest()
    json.dump(m, open(os.path.join(d, "belt.json"), "w"))
F.make_belt(os.path.join(HOME, "belts", "one-belt"), belt_id="one-belt"); second_belt("two-belt", "b-"); second_belt("zz-copy", "")
W.State.reload(); n0 = SEEN["embeds"]
t("a belt that reuses another belt's expert ids is skipped with a reason, and the app still starts", len(W.State.belts.C) == 28 and any("already used" in e for e in W.State.errors), W.State.errors); shutil.rmtree(os.path.join(HOME, "belts", "zz-copy"))
json.dump(W.hash_pass("a long test passphrase"), open(os.path.join(HOME, "pass.json"), "w"))
srv = W.serve("127.0.0.1", 0, refresh=False); PORT = srv.server_address[1]; threading.Thread(target=srv.serve_forever, daemon=True).start()
def call(path, body=None, ck=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30); h = {"X-PHD": "1", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    c.request("POST" if body is not None else "GET", path, json.dumps(body) if body is not None else None, h); r = c.getresponse(); return r.status, r.read(), r.getheader("Set-Cookie")
def live(ck, **b): return [json.loads(x) for x in call("/api/chat", dict(b, stream=True), ck)[1].splitlines()]
s, _, ck = call("/api/login", {"p": "a long test passphrase"}); ck = ck.split(";")[0]
t("belt vectors are saved, so a second load asks the matching model nothing", SEEN["embeds"] == n0 and os.path.exists(os.path.join(HOME, "belt-vectors.json")), (n0, SEEN["embeds"]))
view = json.loads(call("/api/belts", ck=ck)[1]); xid = view["cartridges"][0]["id"]
ev = live(ck, m="PLANTED-QUESTION my landlord sent a lease"); st = [e["stage"] for e in ev]
t("live steps arrive in order and end with the finished answer", st[0] == "routing" and "chosen" in st and st.index("reading") < st.index("thinking") < st.index("writing") and st[-1] == "done", st)
t("the pieces add up to the answer, and hidden thinking is never sent", "".join(e.get("delta", "") for e in ev) == "Hello there. **Done**" and "hidden thought" not in json.dumps(ev) and "Hello there." in ev[-1]["out"], ev[-1])
t("answers use quick thinking unless asked", SEEN["effort"][-1] == "low"); live(ck, m="a harder question about my lease", think=True); t("Think longer uses more thinking", SEEN["effort"][-1] == "medium", SEEN["effort"])
ev = live(ck, m="anything at all here", expert=xid); t("asking one expert skips the search", "routing" not in [e["stage"] for e in ev] and ev[-1]["cartridges"] == [xid], ev[-1])
t("an unknown expert id falls back to the search", live(ck, m="my landlord and my lease", expert="no-such-expert")[-1]["stage"] == "done")
MODE["fin"] = "length"; t("an answer that hits the limit says so", live(ck, m="my landlord again")[-1].get("cut") is True); MODE["fin"] = "stop"
t("a normal answer is not marked cut", live(ck, m="my landlord again")[-1].get("cut") is False)
n = len(SEEN["effort"]); t("'test' answers at once without the model", "working" in live(ck, m="test")[-1]["out"] and len(SEEN["effort"]) == n)
s, raw, _ = call("/api/chat", {"m": "my landlord"}, ck); t("the plain one-reply form still works", s == 200 and json.loads(raw)["out"], raw[:200])
t("every model call carries the key", all(a == "Bearer " + "k" * 32 for a in SEEN["auth"]), set(SEEN["auth"]))
MODE["long"] = 400; import socket
q = json.dumps({"m": "my landlord, a long one", "stream": True}); so = socket.create_connection(("127.0.0.1", PORT)); so.sendall(f"POST /api/chat HTTP/1.1\r\nHost: x\r\nX-PHD: 1\r\nCookie: {ck}\r\nContent-Length: {len(q)}\r\n\r\n{q}".encode()); time.sleep(0.8); so.close(); time.sleep(1.5); MODE["long"] = 0
t("Stop reaches the model", SEEN["stopped"] == 1, SEEN["stopped"]); t("after Stop the next question answers", live(ck, m="my landlord")[-1]["stage"] == "done")
e0 = SEEN["embeds"]; s, raw, _ = call("/api/belts/set", {"ids": ["one-belt"], "on": False}, ck); j = json.loads(raw)
t("a belt can be switched off without deleting it", s == 200 and {c["belt"] for c in j["view"]["cartridges"]} == {"two-belt"} and len(j["belts"]) == 2 and SEEN["embeds"] == e0, raw[:300])
W.State.reload(); t("it stays off after a reload", {c["_belt"] for c in W.State.belts.C} == {"two-belt"})
call("/api/belts/set", {"ids": ["one-belt"], "on": True}, ck); t("and comes back on", len({c["_belt"] for c in W.State.belts.C}) == 2)
t("switching an unknown belt is refused", call("/api/belts/set", {"ids": ["../x"], "on": False}, ck)[0] == 400)
s, raw, _ = call("/api/belts/one-belt", ck=ck); d = json.loads(raw); t("the belt window gets 14 experts with what they cover", s == 200 and len(d["experts"]) == 14 and all(k in d["experts"][0] for k in ("covers", "not_covered", "signals", "sources", "brief")), raw[:200])
t("belt details need sign-in", call("/api/belts/one-belt")[0] == 401); t("an unknown belt is a plain 404", call("/api/belts/nope", ck=ck)[0] == 404)
import io, zipfile, belt_admin as BA
def zipped(bid, src):
    o = io.BytesIO(); z = zipfile.ZipFile(o, "w"); d0 = os.path.join(HOME, "belts", src)
    for f in sorted(os.listdir(d0)):
        raw = open(os.path.join(d0, f), "rb").read()
        if f == "belt.json": m = json.loads(raw); m["belt_id"] = bid; raw = json.dumps(m).encode()
        z.writestr(bid + "/" + f, raw)
    z.close(); return o.getvalue()
try: BA.install_zip(HOME, zipped("third-belt", "one-belt"), W.host.load_belt); why = ""
except BA.BeltError as e: why = str(e)
t("adding a belt that reuses expert ids is refused in plain words and saves nothing", "already used by the belt 'one-belt'" in why and not os.path.exists(os.path.join(HOME, "belts", "third-belt")), why)
t("adding the same belt again still replaces it", BA.install_zip(HOME, zipped("one-belt", "one-belt"), W.host.load_belt)["replaced"] == ["one-belt"])
t("a changed belt file is refused, not shown", (open(os.path.join(HOME, "belts", "two-belt", "b-" + d["experts"][0]["id"] + ".pack.json"), "a").write(" "), call("/api/belts/two-belt", ck=ck)[0])[1] == 400)
logs = "".join(open(os.path.join(HOME, "logs", f), errors="replace").read() for f in os.listdir(os.path.join(HOME, "logs")))
t("the log has the timing of each step and no question text", "read_s" in logs and "reused_tokens" in logs and "chat.stopped" in logs and "PLANTED" not in logs and "landlord" not in logs)
import phd_launch as L, phd_setup as PS
cd = os.path.join(HOME, "certs"); PS.make_ca(cd); sp, port = L.loading_page(cd, (0,))
cx = ssl._create_unverified_context(); c = http.client.HTTPSConnection("127.0.0.1", port, context=cx, timeout=5); c.request("GET", "/"); r = c.getresponse(); body = r.read()
c = http.client.HTTPSConnection("127.0.0.1", port, context=cx, timeout=5); c.request("GET", "/api/me"); r2 = c.getresponse().status
t("the loading page shows on the app's address and says not ready", r.status == 200 and b"Loading the AI model" in body and r2 == 503); sp.shutdown(); sp.server_close()
import http.server; again = http.server.ThreadingHTTPServer(("127.0.0.1", port), W.H); t("the app can take over the same address", again.server_address[1] == port); again.server_close()
class R:
    def __init__(s, o): s.stdout = o; s.returncode = 0
t("Firefox is only touched where setup added our certificate", PS.root_trusted(run=lambda *a, **k: R("Subject: CN=" + PS.ROOT_CN)) and not PS.root_trusted(run=lambda *a, **k: R("nothing found")))
L.DATA = HOME; k1 = L.model_key(); t("the model key is random, long and kept", len(k1) >= 32 and L.model_key() == k1)
t("the graphics choice counts reading time", L.typical_seconds(400, 12) < L.typical_seconds(60, 21))
H = W.host; real = H.emb; vec = {"q": [1.0, 0.0]}; H.emb = lambda xs: [vec["q"]]
import math
def at(x): return [x, math.sqrt(1 - x * x)]
def moves(msg, mine, best): return H.new_topic(msg, {"cartridge_id": "a"}, [(at(mine), {"cartridge_id": "a"}), (at(best), {"cartridge_id": "b"})])
t("a follow-up stays with its expert", not moves("make it shorter", 0.18, 0.42) and not moves("What tools do I need?", 0.38, 0.47))
t("a full question on another subject moves on", moves("How do I run a generator safely in a power cut?", 0.29, 0.39) and moves("What is the capital of Peru?", 0.20, 0.28))
H.emb = real
print(f"{ok}/{ok + bad} passed"); shutil.rmtree(HOME, ignore_errors=True); sys.exit(1 if bad else 0)
