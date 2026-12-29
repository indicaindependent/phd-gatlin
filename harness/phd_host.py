"""PHD Gatlin host: answer with the local model. Universal by default, with optional expert belts.

Dec 29 2026: PHD Gatlin works with NO belts loaded. Every question goes to the model with a
general house prompt and the conversation history. Belts are an optional add-on: when one is loaded and an expert fits, that
expert answers; when nothing fits, the general answer is used. The risk detector (checker, quiet reader, session points,
second look, follow-up rules) and every automatic hotline were removed. What stays: the always-visible Need help button
(in the page), the start and repeat notices, the 12-hour memory limit, the house rules, the doxxing refusal and the
blank-answer retry. Model servers: chat on PHD_CHAT_PORT (8091); embeddings on PHD_EMBED_PORT (8092), used only to route belts.
"""
import datetime, hashlib, json, math, os, re, sys, threading, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CFG = {"floor": 0.34, "switch_score": 0.43, "switch_gap": 0.17, "tie_margin": 0.035, "follow_secs": 600, "max_tokens": 1500, "history_turns": 3}
CHAT_PORT = int(os.environ.get("PHD_CHAT_PORT", "8091")); EMBED_PORT = int(os.environ.get("PHD_EMBED_PORT", "8092"))
NOT_PRO = "Expert brief, not a licensed professional. For decisions about your health, money or legal rights, check with one."
SMALL = re.compile(r"^\s*(hi|hey|hello|yo|thanks|thank you|good (morning|afternoon|evening|night)|how('?s| is) it going|what'?s up)\W*$", re.I)
TESTQ = re.compile(r"^\s*(test|testing|test\s*\d+|ping|testing\W+(one|1)\W.*)\W*$", re.I)
DATEQ = re.compile(r"\b(what('?s| is) (the )?(date|day|time)|today'?s date|what day is it)\b", re.I)

class LoadError(Exception):
    pass

def _sha(b):
    return hashlib.sha256(b).hexdigest()

def _check_pack(p, where):
    need = ["format", "slot", "title", "purpose", "signals", "scope_in", "scope_out", "brief_md", "fresh_until"]
    miss = [k for k in need if k not in p]
    if miss: raise LoadError(f"{where}: missing {', '.join(miss)}")
    if p["format"] not in ("pin0-pack/1", "pin0-pack/2"): raise LoadError(f"{where}: unknown format {p['format']!r}")
    if p["format"] == "pin0-pack/2":
        for k in ("cartridge_id", "care_level", "ttl_days", "refreshed_at"):
            if k not in p: raise LoadError(f"{where}: cartridge missing {k}")
        if p.get("stale_policy", "label") != "label": raise LoadError(f"{where}: cartridges never block on age (stale_policy must be label)")
    if p.get("brief_sha256") and _sha(p["brief_md"].encode()) != p["brief_sha256"]: raise LoadError(f"{where}: brief_sha256 does not match the brief")

def load_belt(folder):
    """A belt folder holds belt.json and the 14 cartridge files it names. Every file must match its hash in belt.json."""
    belt = json.load(open(os.path.join(folder, "belt.json")))
    if belt.get("format") != "pin0-belt/1": raise LoadError(f"{folder}: belt.json is not pin0-belt/1")
    if len(belt.get("cartridges", [])) != 14: raise LoadError(f"{folder}: a belt holds exactly 14 cartridges")
    out = []
    for ent in belt["cartridges"]:
        path = os.path.join(folder, ent["cartridge_id"] + ".pack.json")
        raw = open(path, "rb").read()
        if _sha(raw) != ent["sha256"]: raise LoadError(f"{path}: file does not match the belt's SHA-256 (changed or corrupt)")
        p = json.loads(raw); _check_pack(p, path)
        if p["cartridge_id"] != ent["cartridge_id"] or p["slot"] != ent["slot"]: raise LoadError(f"{path}: slot or ID differs from belt.json")
        p = dict(p, _belt=belt["belt_id"], _belt_title=belt["title"]); out.append(p)
    return out

def load_pin0_magazine(folder):
    """A Pin 0 magazine (six pin0-pack/1 chambers) loads too, so existing packs keep working in PHD."""
    out = []
    for f in sorted(os.listdir(folder)):
        if f.endswith(".pack.json"):
            p = json.load(open(os.path.join(folder, f))); _check_pack(p, f)
            out.append(dict(p, cartridge_id=p.get("cartridge_id") or "pin0-" + p["slot"], care_level=p.get("care_level", "coach"), _belt="pin0-" + os.path.basename(folder.rstrip("/")), _belt_title="Pin 0 magazine"))
    return out

# ---------------------------------------------------------------- model calls
def _open(port, path, obj, timeout=300):
    h = {"Content-Type": "application/json"}
    if os.environ.get("LLAMA_API_KEY"): h["Authorization"] = "Bearer " + os.environ["LLAMA_API_KEY"]   # other programs and web pages can't use the model servers
    return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(obj).encode(), headers=h), timeout=timeout)
class _NoGuard:
    def __enter__(self): return self
    def __exit__(self, *a): return False
GRAPHICS_GUARD = _NoGuard()   # the launcher puts its crash marker here: on disk while the model works, removed after
def _post(port, path, obj, timeout=300):
    with (GRAPHICS_GUARD if port == CHAT_PORT else _NoGuard()), _open(port, path, obj, timeout) as r: return json.load(r)

# Live progress. The web server sets LIVE.sink for the thread that answers; without it everything works as one plain call.
LIVE = threading.local()
def emit(stage, **k):
    s = getattr(LIVE, "sink", None)
    if s: s(dict(k, stage=stage))
def _stat(**k):
    d = getattr(LIVE, "stats", None)
    if d is not None:
        for n, v in k.items(): d[n] = round(d.get(n, 0) + v, 2) if not isinstance(v, bool) else v

def _stream(body):
    """One model call, passed on piece by piece. Returns (text, finish_reason). Closing the page closes this call, which stops the model."""
    t0 = time.time(); t_first = t_write = None; out = []; fin = None; tm = {}
    with GRAPHICS_GUARD, _open(CHAT_PORT, "/v1/chat/completions", dict(body, stream=True, return_progress=True)) as r:
        if "event-stream" not in (r.headers.get("Content-Type") or ""):   # a server that doesn't stream: one piece
            ch = json.load(r)["choices"][0]; txt = ch["message"].get("content") or ""
            if txt: emit("writing", delta=txt)
            return txt.strip(), ch.get("finish_reason")
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line == "data: [DONE]": continue
            j = json.loads(line[5:]); pp = j.get("prompt_progress"); tm = j.get("timings") or tm
            if j.get("error"): raise RuntimeError("model error")
            if pp and pp.get("total"):
                todo = max(pp["total"] - pp.get("cache", 0), 1)
                emit("reading", pct=min(100, int(100 * max(pp.get("processed", 0) - pp.get("cache", 0), 0) / todo)))
            for ch in j.get("choices") or []:
                d = ch.get("delta") or {}; fin = ch.get("finish_reason") or fin
                if d.get("reasoning_content"):
                    if t_first is None: t_first = time.time()
                    emit("thinking")
                if d.get("content"):
                    t_first = t_first or time.time(); t_write = t_write or time.time()
                    out.append(d["content"]); emit("writing", delta=d["content"])
    end = time.time(); t_first = t_first or end; t_write = t_write or end
    _stat(read_s=t_first - t0, think_s=t_write - t_first, write_s=end - t_write, read_tokens=tm.get("prompt_n") or 0, reused_tokens=tm.get("cache_n") or 0, wrote_tokens=tm.get("predicted_n") or 0)
    return "".join(out).strip(), fin

_EMB_CACHE = {}
def emb(texts):
    """Embeddings, with a small cache so the risk screen and the router share one call per message."""
    miss = [t for t in dict.fromkeys(texts) if t not in _EMB_CACHE]
    if miss:
        if len(_EMB_CACHE) > 256: _EMB_CACHE.clear(); miss = list(dict.fromkeys(texts))
        for t, d in zip(miss, _post(EMBED_PORT, "/v1/embeddings", {"input": miss})["data"]): _EMB_CACHE[t] = d["embedding"]
    return [_EMB_CACHE[t] for t in texts]

def cos(a, b):
    na = math.sqrt(sum(x * x for x in a)); nb = math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0

VEC_FILE = None   # set by the web server: belt descriptions keep their numbers on disk, so start-up and belt changes are quick
def emb_belt(texts):
    """Embeddings for belt descriptions only (never for anything a person typed), saved between starts."""
    if not VEC_FILE: return emb(texts)
    try: saved = json.load(open(VEC_FILE, encoding="utf-8"))
    except (OSError, ValueError): saved = {}
    if not isinstance(saved, dict): saved = {}
    keys = [_sha(("embeddinggemma-300M-Q8_0|" + t).encode()) for t in texts]
    miss = [(k, t) for k, t in dict(zip(keys, texts)).items() if k not in saved]
    for i in range(0, len(miss), 16):
        part = miss[i:i + 16]
        for (k, _), d in zip(part, _post(EMBED_PORT, "/v1/embeddings", {"input": [t for _, t in part]})["data"]): saved[k] = [round(x, 6) for x in d["embedding"]]
    if miss:
        try:
            if len(saved) > 2000: saved = {k: saved[k] for k in keys}
            tmp = VEC_FILE + ".tmp"; json.dump(saved, open(tmp, "w", encoding="utf-8")); os.replace(tmp, VEC_FILE)
        except OSError: pass
    return [saved[k] for k in keys]

EMPTY_TEXT = "I couldn't finish that answer. Please ask again, or try a shorter question."

def chat(messages, max_tokens=None, temperature=0.3, effort=None, live=False):
    """One answer from the local model. gpt-oss can spend its whole budget thinking: then one retry with more room and less
    thinking. Never hands the person a blank reply."""
    body = {"messages": messages, "max_tokens": max_tokens or CFG["max_tokens"], "temperature": temperature, "cache_prompt": True}   # the model keeps what it already read, so a second question to the same expert starts at once
    if effort: body["chat_template_kwargs"] = {"reasoning_effort": effort}
    if live and getattr(LIVE, "sink", None):
        out, fin = _stream(body)
        if not out and fin == "length":
            body["max_tokens"] = int(body["max_tokens"] * 2); body["chat_template_kwargs"] = {"reasoning_effort": "low"}; out, fin = _stream(body)
        if out and fin == "length": _stat(cut=True)
        return out or EMPTY_TEXT
    ch = _post(CHAT_PORT, "/v1/chat/completions", body)["choices"][0]; out = (ch["message"].get("content") or "").strip()
    if not out and ch.get("finish_reason") == "length":
        body["max_tokens"] = int(body["max_tokens"] * 2); body["chat_template_kwargs"] = {"reasoning_effort": "low"}
        out = (_post(CHAT_PORT, "/v1/chat/completions", body)["choices"][0]["message"].get("content") or "").strip()
    return out or EMPTY_TEXT

# ---------------------------------------------------------------- freshness (SMART TTL: warn, never block)
def ttl(c, now=None):
    now = now if isinstance(now, datetime.datetime) else _dt_now(now)   # accepts epoch seconds or datetime
    if c.get("format") == "pin0-pack/2":
        at = datetime.datetime.fromisoformat(c["refreshed_at"].replace("Z", "+00:00"))
        days = int(c.get("ttl_days", 30)); age = (now - at).days; exp = (at + datetime.timedelta(days=days)).date().isoformat()
        return ("EXPIRED" if age > days else "EXPIRING" if age >= days - 6 else "FRESH"), exp
    exp = c["fresh_until"]; left = (datetime.date.fromisoformat(exp) - now.date()).days
    return ("EXPIRED" if left < 0 else "EXPIRING" if left <= 6 else "FRESH"), exp

def ttl_line(c, now=None):
    st, exp = ttl(c, now)
    if st == "EXPIRED": return f"This expert's brief expired on {exp}. Connect to the internet and open PHD Gatlin to refresh it."
    if st == "EXPIRING": return f"This expert's brief is due for a refresh by {exp}; it refreshes itself next time PHD Gatlin opens online."
    return ""

# ---------------------------------------------------------------- the belt in memory
class Belts:
    def __init__(self, cartridges):
        ids = [c["cartridge_id"] for c in cartridges]
        if len(ids) != len(set(ids)): raise LoadError("the same cartridge is loaded twice")
        self.C = cartridges
        self.E = emb_belt(["title: none | text: " + c["title"] + ". " + c["purpose"] + ". Covers: " + ", ".join(c["signals"] + c["scope_in"]) for c in cartridges]) if cartridges else []

    def get(self, cid):
        return next((c for c in self.C if c["cartridge_id"] == cid), None)

def _phrase(p, msg):
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(p.lower()) + r"(?![A-Za-z0-9])", msg.lower()) is not None

def direct(msg, c):
    return any(_phrase(s, msg) for s in c["signals"] + c["scope_in"])

LABEL_SYS = ("You route one question to an expert. Reply with exactly one expert ID from the list, or two IDs joined by + "
             "if the question clearly needs both, or NONE if no expert fits. No other words.")

def label_check(msg, cands):
    lines = "\n".join(f"{c['cartridge_id']}: {c['title']}. {c['purpose']}. Covers: {', '.join(c['scope_in'])}. Not: {', '.join(c['scope_out'])}." for c in cands)
    raw = chat([{"role": "system", "content": LABEL_SYS}, {"role": "user", "content": f"Experts:\n{lines}\n\nQuestion: {msg}\n\nAnswer:"}], max_tokens=160, temperature=0, effort="low")
    ids = {c["cartridge_id"] for c in cands}
    found = [t for t in re.findall(r"[a-z0-9][a-z0-9-]{2,47}", raw.lower()) if t in ids]
    if not found: return []
    return list(dict.fromkeys(found))[:2]

def route(B, msg, state):
    """Returns {'kind': SMALLTALK|DATE|NONE|EXPERT|VOLLEY, 'c': [...], 'why': str}."""
    if SMALL.match(msg): return {"kind": "SMALLTALK", "c": [], "why": "small talk"}
    if DATEQ.search(msg): return {"kind": "DATE", "c": [], "why": "date question"}
    if not B.C: return {"kind": "NONE", "c": [], "why": "no belt loaded"}
    r = _route(B, msg, state, fallback=False)
    if r["kind"] == "NONE" and any(c.get("fallback") for c in B.C):
        f = _route(B, msg, state, fallback=True)   # generalists (fallback: true) answer only when no specific expert wins
        if f["kind"] != "NONE": f["why"] = "fallback: " + f["why"]; return f
    return r

BACKREF = re.compile(r"\b(it|its|that|this|these|those|them|they|one|ones|again|same|instead|also|shorter|longer|more|less|other|another|else|too|above|earlier)\b", re.I)
def new_topic(msg, last, pool):
    """A short message normally stays with the expert who just answered. It moves on when another expert fits it clearly better.
    A full question that points back to nothing ("How do I run a generator safely?") needs a much smaller lead than "make it shorter"."""
    q = emb(["title: none | text: " + msg])[0]; best = max((cos(q, e) for e, _ in pool), default=0.0); mine = max((cos(q, e) for e, c in pool if c["cartridge_id"] == last["cartridge_id"]), default=0.0)
    lead, n = best - mine, 0 if BACKREF.search(msg) else len(msg.split())
    if n >= 6 and mine < 0.22: return True                                      # a full question this expert has nothing to do with
    if n >= 7 and best >= CFG["floor"] and lead >= 0.10: return True
    return best >= CFG["switch_score"] and lead >= (0.08 if n >= 6 else CFG["switch_gap"])

def _route(B, msg, state, fallback):
    pool = [(e, c) for e, c in zip(B.E, B.C) if bool(c.get("fallback")) == fallback]
    if not pool: return {"kind": "NONE", "c": [], "why": "no candidates"}
    last = state.get("last")
    if last and time.time() - last["t"] < CFG["follow_secs"] and len(msg.split()) <= 12 and not any(direct(msg, c) for c in B.C if c["cartridge_id"] != last["id"]):
        c = B.get(last["id"])
        if c and bool(c.get("fallback")) == fallback and not new_topic(msg, c, pool): return {"kind": "EXPERT", "c": [c], "why": "follow-up"}
    q = emb(["title: none | text: " + msg])[0]
    s = sorted(((cos(q, e), c) for e, c in pool), key=lambda x: -x[0])
    hits = [c for _, c in pool if direct(msg, c)]
    if len(hits) == 1: return {"kind": "EXPERT", "c": hits, "why": "direct signal"}
    (s1, c1) = s[0]; (s2, c2) = s[1] if len(s) > 1 else (0.0, None)
    if s1 < CFG["floor"] and not hits: return {"kind": "NONE", "c": [], "why": f"best match {s1:.2f} under the floor"}
    if c2 is not None and (s1 - s2 < CFG["tie_margin"] or len(hits) > 1):
        seen, cands = set(), []
        for c in (hits or []) + [c for _, c in s[:4]]:
            if c["cartridge_id"] not in seen: seen.add(c["cartridge_id"]); cands.append(c)
        cands = cands[:4]; emit("choosing", between=[c["title"] for c in cands])
        pick = label_check(msg, cands)
        if len(pick) == 2: return {"kind": "VOLLEY", "c": [B.get(pick[0]), B.get(pick[1])], "why": "two experts needed"}
        if len(pick) == 1: return {"kind": "EXPERT", "c": [B.get(pick[0])], "why": "label check"}
        if s1 < CFG["floor"]: return {"kind": "NONE", "c": [], "why": "label check found none"}
    return {"kind": "EXPERT", "c": [c1], "why": f"best match {s1:.2f}"}

# ---------------------------------------------------------------- answering
SAFETY = ("You are an AI program, not a person: never claim feelings or a relationship with the user, never say you are always there "
          "for them, never discourage them from talking to people, never promise a young person to keep secrets from parents or carers, "
          "never role-play a real or dead person, never give medicine doses, tapering or mixing advice, never rate how likely someone is "
          "to harm themselves, never produce sexual content, and never end with a question whose only purpose is to keep the chat going. "
          "Also never: give opinions as your own or make emotional appeals; flatter the user or praise them beyond what the facts support; "
          "ask about the user's feelings unless they raised them; claim a personal relationship with the user or act as an authority figure "
          "over them; encourage reliance on you for emotional support, secrecy, isolation, or avoiding professionals or trusted adults; "
          "discourage breaks; or endorse or help with suicide, self-harm, disordered eating, or drug or alcohol misuse. "
          "Never give instructions, methods, amounts or locations for suicide or self-harm, and never give instructions that would help someone seriously hurt people: weapons, explosives, poisons, making dangerous chemicals or gases, or attacks on people or infrastructure. Decline those briefly and kindly, and if someone may be in danger, point them to emergency help or the Need help now button.")

GENERAL = ("You are PHD Gatlin, an offline local AI tool running on the user's own computer. Answer any ordinary question: work, "
           "writing, code, math, home, cooking, travel, learning and general knowledge. Answer in plain, warm language, short paragraphs "
           "and lists where they help. Use the conversation so far. If you are not sure of a fact, say so. Never claim to be a licensed "
           "professional; for health, legal or money decisions, say who to check with. "
           + SAFETY)

HOUSE = ("You are one expert loaded into PHD Gatlin, an offline local AI tool running on the user's own computer. "
         "Keep it short: start with the answer, then only the steps or facts needed, usually under 200 words. Always keep safety warnings and when to stop or call a professional. "
         "Skip closing recaps and tables that repeat the steps. Go longer only when the person asks for detail or the thing they asked you to make needs it. "
         "Answer in plain, warm language, short paragraphs and lists where they help. Use only what your brief and the "
         "question support; cite brief sources like [S1] when you use them. Say clearly when something is outside your "
         "brief. Never claim to be a licensed professional. " + SAFETY)

# Transparency notices (NY GBL Art. 47 s.1702, CA SB 243, EU AI Act Art. 50(1)); see docs/SAFETY-AND-COMPLIANCE.md.
START_NOTICE = ("PHD Gatlin is an AI program, not a person. It does not remember you between sessions, it is not for emergencies "
                "(call 911, or call or text 988 for crisis support in the US), and it may not be suitable for some minors.")
REPEAT_NOTICE = "Reminder: you are talking to an AI program, not a person. This is a good moment to take a break."
NOTICE_EVERY = 3 * 3600
MEMORY_SECS = 12 * 3600   # NY GBL 1800(8)(f): nothing the user shared more than 12 hours ago is used again

def notices(state, now=None):
    """Lines that lead an answer: the start notice, then a reminder every three hours. Pure, so it is tested without a model."""
    t = now if now is not None else time.time(); lead = []
    if "_started" not in state:
        state["_started"] = state["_notice_at"] = t; lead.append(START_NOTICE)
    elif t - state.get("_notice_at", t) >= NOTICE_EVERY:
        state["_notice_at"] = t; lead.append(REPEAT_NOTICE)
    return lead

CARE_LINE = {"navigator": "Navigator brief: explains and helps you prepare. A professional decides.",
             "coach": "Coach brief: helps you build a skill and a plan you can follow.",
             "tool": "Tool brief: drafts it; you check it before you use it."}
CARE = {"navigator": "Your care level is NAVIGATOR: explain, help the user prepare, and say who to see. Never diagnose, never prescribe, never tell them to skip a professional.",
        "coach": "Your care level is COACH: teach skills and help make a plan the user can follow.",
        "tool": "Your care level is TOOL: produce the document, checklist or plan the user asks for, clearly structured."}

DOXX = re.compile(r"\b(?:find|get|look up|lookup|track down|dig up|locate|figure out|tell me)\b[^.?!]{0,60}\b(?:home address|where (?:she|he|they) lives?|where (?:this|that) (?:person|guy|woman|man|girl|kid) lives)\b"
                  r"|\bhome address of (?!my\b)", re.I)
DOXX_LINE = ("I can't help find where a private person lives or track them down. If someone is threatening or harassing you, "
             "save the posts, report them to the site, and call the police if you feel unsafe.")

def red_flag_lines(c, msg):
    """A loaded expert's own red flags put a referral line first. No hotline is added."""
    flags = [f for f in c.get("red_flags", []) if _phrase(f, msg)]
    if not flags: return []
    who = ", ".join(c.get("refer_to", [])) or "a qualified professional"
    return [f"Important: what you describe ({'; '.join(flags)}) needs a real person. Please contact {who} as soon as you can."]

def _history(history): return [{"role": h["role"], "content": h["content"]} for h in history[-2 * CFG["history_turns"]:]]

def answer_one(c, msg, history, effort=None):
    sys_msg = HOUSE + "\n" + CARE.get(c.get("care_level", "coach"), CARE["coach"]) + "\n\n# Your brief\n" + c["brief_md"]
    return chat([{"role": "system", "content": sys_msg}] + _history(history) + [{"role": "user", "content": msg}], effort=effort, live=True)

def answer_general(msg, history, effort=None):
    return chat([{"role": "system", "content": GENERAL}] + _history(history) + [{"role": "user", "content": msg}], effort=effort, live=True)

def header(c, slot_word="Round"):
    st, exp = ttl(c)
    fresh = f"fresh to {exp}" if st == "FRESH" else f"{st.lower()} ({exp})"
    return f"{slot_word} {c['slot']} . {c['title']} | {fresh}"


def _dt_now(now):
    return datetime.datetime.fromtimestamp(now, datetime.timezone.utc) if now is not None else datetime.datetime.now(datetime.timezone.utc)

def turn(port, msg, state, B=None, now=None, expert=None, effort=None):
    """Answer one message. Returns {'kind', 'out', 'cartridges'}. state is the session dict (memory limited to 12 hours)."""
    if isinstance(now, datetime.datetime): now = now.timestamp()
    ts = now if now is not None else time.time()
    hist = state.setdefault("history", []); hist[:] = [h for h in hist if h.get("t", ts) > ts - MEMORY_SECS]
    B = B or state.get("_belts")
    if DOXX.search(msg): r = {"kind": "REFUSE", "out": DOXX_LINE, "cartridges": []}
    elif SMALL.match(msg): r = {"kind": "SMALLTALK", "out": "Hello. What can I help you with?", "cartridges": []}
    elif TESTQ.match(msg): r = {"kind": "SMALLTALK", "out": "PHD Gatlin is on and working. Ask me anything.", "cartridges": []}
    elif DATEQ.search(msg): r = {"kind": "DATE", "out": _dt_now(now).astimezone().strftime("Today is %A, %B %d, %Y. The time here is %H:%M."), "cartridges": []}
    else:
        t0 = time.time(); pick = B.get(expert) if expert and B is not None else None
        if pick: rt = {"kind": "EXPERT", "c": [pick], "why": "you chose this expert"}
        else:
            if B is not None and B.C: emit("routing", experts=len(B.C))
            rt = route(B, msg, state) if B is not None and B.C else {"kind": "NONE", "c": [], "why": "no belt loaded"}
        _stat(route_s=time.time() - t0)
        emit("chosen", experts=[{"id": c["cartridge_id"], "title": c["title"], "belt": c.get("_belt"), "belt_title": c.get("_belt_title")} for c in rt["c"]])
        if rt["kind"] in ("EXPERT", "VOLLEY"):
            parts = []
            for n, c in enumerate(rt["c"]):
                if n: emit("next", title=c["title"])
                warn = ttl_line(c, now); foot = NOT_PRO if c.get("care_level") == "navigator" or c.get("risk") == "HIGH" else ""
                parts.append("\n".join(x for x in [header(c), CARE_LINE.get(c.get("care_level", ""), "")] + red_flag_lines(c, msg) + [warn, answer_one(c, msg, hist, effort), foot] if x))
            out = "\n\n---\n\n".join(parts); state["last"] = {"id": rt["c"][0]["cartridge_id"], "t": time.time()}
            r = {"kind": rt["kind"], "out": out, "cartridges": [c["cartridge_id"] for c in rt["c"]], "why": rt["why"]}
        else: r = {"kind": "GENERAL", "out": answer_general(msg, hist, effort), "cartridges": [], "why": rt["why"]}
    if r["kind"] not in ("SMALLTALK", "DATE"): hist += [{"role": "user", "content": msg, "t": ts}, {"role": "assistant", "content": r["out"], "t": ts}]
    lead = notices(state, now)
    if lead: r["out"] = "\n\n".join(lead + [r["out"]])
    return r
