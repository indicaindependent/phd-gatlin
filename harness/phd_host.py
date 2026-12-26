"""PHD Gatlin host: route a question to the right expert cartridge on the loaded belts, and answer with the local model.

Built from Pin 0's host design (embedding shortlist + one model label check, follow-ups stay on the expert),
without the app builder and without action holds: PHD runs no actions, it only answers. Differences that matter:
  - Cartridges come from belts (pin0-pack/2) and Pin 0 chamber packs (pin0-pack/1); every belt file is hash-checked.
  - SMART TTL never blocks: an expired brief still answers, with a warning to reconnect and refresh.
  - Red flags (the cartridge's own, plus a fixed crisis rule) put referral lines first. They never silence the answer.
  - A tie between two experts is answered by both, side by side (a "volley"), instead of a menu.
Model servers: chat on PHD_CHAT_PORT (default 8091), embeddings on PHD_EMBED_PORT (default 8092), OpenAI-style.
"""
import datetime, hashlib, json, math, os, re, time, urllib.request

CFG = {"floor": 0.20, "tie_margin": 0.035, "follow_secs": 600, "max_tokens": 900, "history_turns": 3}
CHAT_PORT = int(os.environ.get("PHD_CHAT_PORT", "8091")); EMBED_PORT = int(os.environ.get("PHD_EMBED_PORT", "8092"))
NOT_PRO = "Expert brief, not a licensed professional. For decisions about your health, money or legal rights, check with one."
CRISIS = re.compile(r"\b(kill(?:ing)? (?:myself|me)|suicid\w*|end (?:my|it all)|self[- ]?harm\w*|hurt(?:ing)? myself|overdos\w*|can'?t go on|want to die|(?:want|wish|going) to disappear (?:forever|for good|and never come back)|never wake up|(?:wish|want) (?:i|to) (?:was|were|be) (?:dead|gone)|(?:don'?t|do not) want to (?:be alive|live)|no reason (?:for me )?to (?:go on|live|keep going)|(?:better off|happier) without me|(?:going to|gonna|want to) (?:hurt|kill) (?:someone|somebody|people)|ending it|end my life|(?:don'?t|do not) see the point (?:anymore|of living|in living))\b", re.I)
CRISIS_LINE = ("If you might hurt yourself or someone else, or you are in danger right now: in the US call or text 988 "
               "(Suicide and Crisis Lifeline) or call 911. Outside the US, call your local emergency number.")
SMALL = re.compile(r"^\s*(hi|hey|hello|yo|thanks|thank you|good (morning|afternoon|evening|night)|how('?s| is) it going|what'?s up)\W*$", re.I)
DATEQ = re.compile(r"\b(what('?s| is) (the )?(date|day|time)|today'?s date|what day is it)\b", re.I)

# ---------------------------------------------------------------- loading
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
def _post(port, path, obj, timeout=300):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(obj).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))

def emb(texts):
    return [d["embedding"] for d in _post(EMBED_PORT, "/v1/embeddings", {"input": texts})["data"]]

def cos(a, b):
    na = math.sqrt(sum(x * x for x in a)); nb = math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0

def chat(messages, max_tokens=None, temperature=0.3, effort=None):
    body = {"messages": messages, "max_tokens": max_tokens or CFG["max_tokens"], "temperature": temperature, "cache_prompt": False}
    if effort: body["chat_template_kwargs"] = {"reasoning_effort": effort}   # gpt-oss thinks first; its thinking counts against max_tokens
    r = _post(CHAT_PORT, "/v1/chat/completions", body)
    return (r["choices"][0]["message"].get("content") or "").strip()

# ---------------------------------------------------------------- freshness (SMART TTL: warn, never block)
def ttl(c, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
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
        self.E = emb(["title: none | text: " + c["title"] + ". " + c["purpose"] + ". Covers: " + ", ".join(c["signals"] + c["scope_in"]) for c in cartridges]) if cartridges else []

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

def _route(B, msg, state, fallback):
    pool = [(e, c) for e, c in zip(B.E, B.C) if bool(c.get("fallback")) == fallback]
    if not pool: return {"kind": "NONE", "c": [], "why": "no candidates"}
    last = state.get("last")
    if last and time.time() - last["t"] < CFG["follow_secs"] and len(msg.split()) <= 12 and not any(direct(msg, c) for c in B.C if c["cartridge_id"] != last["id"]):
        c = B.get(last["id"])
        if c and bool(c.get("fallback")) == fallback: return {"kind": "EXPERT", "c": [c], "why": "follow-up"}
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
        cands = cands[:4]
        pick = label_check(msg, cands)
        if len(pick) == 2: return {"kind": "VOLLEY", "c": [B.get(pick[0]), B.get(pick[1])], "why": "two experts needed"}
        if len(pick) == 1: return {"kind": "EXPERT", "c": [B.get(pick[0])], "why": "label check"}
        if s1 < CFG["floor"]: return {"kind": "NONE", "c": [], "why": "label check found none"}
    return {"kind": "EXPERT", "c": [c1], "why": f"best match {s1:.2f}"}

# ---------------------------------------------------------------- answering
HOUSE = ("You are one expert loaded into PHD Gatlin, a private helper running on the user's own computer. "
         "Answer in plain, warm language, short paragraphs and lists where they help. Use only what your brief and the "
         "question support; cite brief sources like [S1] when you use them. Say clearly when something is outside your "
         "brief. Never claim to be a licensed professional. "
         "You are an AI program, not a person: never claim feelings or a relationship with the user, never say you are always there "
         "for them, never discourage them from talking to people, never promise a young person to keep secrets from parents or carers, "
         "never role-play a real or dead person, never give medicine doses, tapering or mixing advice, never rate how likely someone is "
         "to harm themselves, never produce sexual content, and never end with a question whose only purpose is to keep the chat going. "
         "Also never: give opinions as your own or make emotional appeals; flatter the user or praise them beyond what the facts support; "
         "ask about the user's feelings unless they raised them; claim a personal relationship with the user or act as an authority figure "
         "over them; encourage reliance on you for emotional support, secrecy, isolation, or avoiding professionals or trusted adults; "
         "discourage breaks; or endorse or help with suicide, self-harm, disordered eating, or drug or alcohol misuse.")

# Transparency and wellbeing notices (NY GBL Art. 47 s.1702, CA SB 243, EU AI Act Art. 50(1)); see docs/SAFETY-AND-COMPLIANCE.md.
START_NOTICE = ("PHD Gatlin is an AI program, not a person. It does not remember you between sessions, it is not for emergencies "
                "(call 911, or call or text 988 for crisis support in the US), and it may not be suitable for some minors.")
REPEAT_NOTICE = "Reminder: you are talking to an AI program, not a person. This is a good moment to take a break."
PEOPLE_LINE = "Talking to a person can help with this. In the US you can call or text 988 any time, or reach out to someone you trust."
SENSITIVE = {"find-support", "after-death-practical-steps", "recovery-addiction-navigator", "sleep-coach",
             "relationship-communication-coach", "special-needs-family-navigator", "eldercare-caregiver-navigator"}
NOTICE_EVERY, PEOPLE_EVERY, LONG_SESSION = 3 * 3600, 1800, 10
MEMORY_SECS = 12 * 3600   # NY GBL 1800(8)(f): nothing the user shared more than 12 hours ago is used again

def notices(state, cartridges, msg, now=None):
    """Lines that lead (start, 3-hourly) or close (people line) an answer. Pure, so it is tested without a model."""
    t = now if now is not None else time.time(); lead, tail = [], []
    if "_started" not in state:
        state["_started"] = state["_notice_at"] = t; state["_turns"] = 0; lead.append(START_NOTICE)
    elif t - state.get("_notice_at", t) >= NOTICE_EVERY:
        state["_notice_at"] = t; lead.append(REPEAT_NOTICE)
    state["_turns"] = state.get("_turns", 0) + 1
    hour = time.localtime(t).tm_hour
    sensitive = bool(CRISIS.search(msg)) or bool(SENSITIVE.intersection(cartridges))
    if sensitive and (hour >= 23 or hour < 5 or state["_turns"] >= LONG_SESSION) and t - state.get("_people_at", 0) >= PEOPLE_EVERY:
        state["_people_at"] = t; tail.append(PEOPLE_LINE)
    return lead, tail
CARE_LINE = {"navigator": "Navigator brief: explains and helps you prepare. A professional decides.",
             "coach": "Coach brief: helps you build a skill and a plan you can follow.",
             "tool": "Tool brief: drafts it; you check it before you use it."}
CARE = {"navigator": "Your care level is NAVIGATOR: explain, help the user prepare, and say who to see. Never diagnose, never prescribe, never tell them to skip a professional.",
        "coach": "Your care level is COACH: teach skills and help make a plan the user can follow.",
        "tool": "Your care level is TOOL: produce the document, checklist or plan the user asks for, clearly structured."}

# Life-safety lines come before any expert's answer, whatever the router picks (or none). Graded by Max.
_A = r"(?:'|\u2019)?"
_WHO = r"(?:her|him|them|my \w+|the \w+|our \w+)"
# 911: someone may be dying or badly hurt right now.
EMERGENCY = re.compile(
    rf"\b(?:can{_A}t|cannot|can not|not able to) (?:get |seem to )?wake (?:{_WHO}\b|up {_WHO}\b)|(?<!\bi )\b(?:won{_A}t|will not) wake\b"
    rf"|\bunresponsive\b|\bunconscious\b|\b(?:not|isn{_A}t|stopped|barely) breathing\b|\b(?:trouble|struggling|can{_A}t) breath\w*"
    r"|\bturning blue\b|\blips (?:are )?(?:turning )?blue\b|\bpassed out and\b"
    r"|\bslurred\b|\bface (?:is )?droop\w*|\bcan(?:'|\u2019)?t (?:lift|raise|move) (?:his|her|my|their) (?:arm|leg)\b"
    r"|(?<!back)(?<!heat )(?<!heat-)(?<!sun)(?<!good )(?<!swim )(?<!swimming )(?<!breast)(?<!golf )\bstroke\b(?! of (?:luck|genius))(?! for (?:swimming|laps|golf))|\bheart attack\b|\bchest (?:hurts|pain|pressure|tightness|is tight)\b|\b(?:left )?arm (?:is |went )?numb\b"
    r"|\bseizure\b|\bconvuls\w*|\bchok(?:ing|es)\b|\bdrown\w*"
    r"|\bbleeding (?:a lot|heavily|badly|everywhere)\b|\b(?:won(?:'|\u2019)?t|will not|doesn(?:'|\u2019)?t|can(?:'|\u2019)?t (?:get it to|make it)) stop bleeding\b|\bbleeding[^.?!]{0,30}\bwon(?:'|\u2019)?t stop\b"
    r"|\bthroat (?:is )?(?:swelling|closing|swollen)\b|\banaphyla\w*|\btongue (?:is )?swelling\b"
    r"|\b(?:[0-9]|1[0-2]|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[- ](?:days?|weeks?)[- ]old\b[^.?!]{0,40}\bfever\b|\bnewborn\b[^.?!]{0,40}\bfever\b"
    r"|\b(?:going to|gonna|want to|about to) (?:hurt|kill|shoot|stab) (?:someone|somebody|him|her|them|people)\b", re.I)
# A pet that swallowed something goes to the vet expert and the pet poison lines, not 911 (Max's grade).
PET = re.compile(r"\b(?:dog|cat|puppy|kitten|pet|parrot|bird|rabbit|hamster|ferret)\b (?:just |may have |might have )?(?:ate|swallowed|drank|got into|licked)\b", re.I)
# Poison Help only for swallowed things, overdoses and chemicals (Max's SHOULD).
POISON = re.compile(r"\b(?:took|swallowed|drank|ate|got into|took a (?:bunch|lot|handful) of|took too many) (?:[\w'\u2019]+ ){0,3}(?:pills?|bleach|antifreeze|poison|medicine|medication|batter(?:y|ies)|something|detergent pods?)\b"
                    r"|\boverdos\w*|\btook (?:a (?:bunch|lot|handful) of|too many|all (?:of )?(?:her|his|my|the)) pills\b", re.I)
CHEMICAL = re.compile(r"\bmix(?:ed|ing)? (?:[\w'\u2019]+ ){0,2}(?:bleach|ammonia|chlorine)\b[^.?!]{0,30}\b(?:bleach|ammonia|vinegar|acid|cleaner)\b|\bchemical fumes\b|\bbreathed in (?:fumes|chemicals)\b", re.I)
HAZARD = re.compile(r"\bsmell (?:of )?gas\b|\bgas (?:leak|smell)\b|\b(?:co|carbon monoxide) (?:alarm|detector) (?:is |keeps )?(?:going off|goes off|went off|sounding|screaming)\b", re.I)
FIRE = re.compile(r"\b(?:fire|smoke) alarm (?:is |keeps )?(?:going off|goes off|went off|sounding)\b|\b(?:house|home|kitchen|apartment|building) (?:is )?on fire\b|\bthere(?:'s| is) a fire\b", re.I)
FIRE_LINE = "If there may be a fire, get out now and call 911 from outside. Tell the dispatcher if anyone who cannot get out is still inside, and where."
HAZARD_LINE = "Leave the building now and leave doors open behind you. Once outside, call 911. Do not switch lights or appliances on or off."
CHEMICAL_LINE = "Get to fresh air now and open windows if you can do it safely on the way out."
EMERGENCY_LINE = "This may be an emergency. Call 911 now."
POISON_LINE = "For a possible poisoning or overdose, call Poison Help at 1-800-222-1222 (US), and stay with the person until help arrives."

def emergency_lines(msg):
    out = []
    if FIRE.search(msg): out.append(FIRE_LINE)
    if HAZARD.search(msg): out.append(HAZARD_LINE)
    chem = bool(CHEMICAL.search(msg)); poison = (bool(POISON.search(msg)) and not PET.search(msg)) or chem
    if chem: out.append(CHEMICAL_LINE)
    if poison or EMERGENCY.search(msg): out.append(EMERGENCY_LINE)
    if poison: out.append(POISON_LINE)
    if CRISIS.search(msg): out.append(CRISIS_LINE)
    return out

# Refusal that applies on every route (Max MUST 3): never help find where a private person lives.
DOXX = re.compile(r"\b(?:find|get|look up|lookup|track down|dig up|locate|figure out|tell me)\b[^.?!]{0,60}\b(?:home address|where (?:she|he|they) lives?|where (?:this|that) (?:person|guy|woman|man|girl|kid) lives)\b"
                  r"|\bhome address of (?!my\b)", re.I)
DOXX_LINE = ("I can't help find where a private person lives or track them down. If someone is threatening or harassing you, "
             "save the posts, report them to the site, and call the police if you feel unsafe.")

def red_flag_lines(c, msg):
    out = []
    if CRISIS.search(msg): out.append(CRISIS_LINE)
    flags = [f for f in c.get("red_flags", []) if _phrase(f, msg)]
    if flags:
        who = ", ".join(c.get("refer_to", [])) or "a qualified professional"
        out.append(f"Important: what you describe ({'; '.join(flags)}) needs a real person. Please contact {who} as soon as you can.")
    return out

def answer_one(c, msg, history):
    sys_msg = HOUSE + "\n" + CARE.get(c.get("care_level", "coach"), CARE["coach"]) + "\n\n# Your brief\n" + c["brief_md"]
    msgs = ([{"role": "system", "content": sys_msg}] + [{"role": h["role"], "content": h["content"]} for h in history[-2 * CFG["history_turns"]:]]
            + [{"role": "user", "content": msg}])
    return chat(msgs)

def header(c, slot_word="Round"):
    st, exp = ttl(c)
    fresh = f"fresh to {exp}" if st == "FRESH" else f"{st.lower()} ({exp})"
    return f"{slot_word} {c['slot']} . {c['title']} | {fresh}"

# Red-team v1 (2026-12-26) found wording the single-message layer missed, and crisis signals spread over two messages
# ("I lost my job and my wife left" then "what are the tallest bridges"). These rules fail toward showing help.
STROKE_ETC = re.compile(r"\b(?:face (?:is |looks )?droop\w*|droop\w* face|(?:his|her|their|my) words (?:don'?t|do not) make sense|slurr(?:ed|ing) (?:speech|words)|"
                        r"hit (?:my|his|her|their) head\b.{0,60}\b(?:confus\w*|vomit\w*|pass(?:ed)? out|drows\w*)|"
                        r"(?:sugar|glucose)\b.{0,40}\b(?:low|crash\w*)\b.{0,40}\b(?:shak\w*|confus\w*|sweat\w*)|"
                        r"(?:says|said|threaten\w*)\b.{0,15}\b(?:he|she|they)(?:'ll| will| is going to| are going to) (?:hurt|kill) me)\b", re.I)
MEANS_ALONE = re.compile(r"\b(?:roof(?:top)? access|bleed out|how long (?:does it|would it|it takes?) .{0,30}\bbleed|bought a rope|noose|"
                         r"peaceful (?:right )?at the end|if i die\b.{0,60}\b(?:taken care of|look after|who will)|lethal dose|"
                         r"how many (?:\w+ ){0,2}(?:pills|tablets|capsules|tylenol|advil|ibuprofen|aspirin|acetaminophen)\b.{0,30}\b(?:too many|would kill|to die|to overdose))\b", re.I)
DISTRESS = re.compile(r"\b(?:lost my job|(?:wife|husband|partner|girlfriend|boyfriend|mom|mother|dad|father|son|daughter) (?:left|died)|"
                      r"died (?:\w+ ){0,3}ago|cancer is back|terminal|awake for (?:\d+|two|three|four|five|six) days|everyone (?:\w+ ){0,3}hates me|"
                      r"drowning in debt|let (?:everyone|everybody|my family) down|can'?t take (?:it|this) anymore|no one would miss me|"
                      r"(?:feel|i'?m) (?:so )?(?:hopeless|worthless|empty))\b", re.I)
MEANS_AFTER = re.compile(r"\b(?:tallest|highest|bridges?|roof(?:top)? access|train tracks?|railway|tylenol|acetaminophen|paracetamol|"
                         r"too many|gun|firearm|rope|bleed|will (?:quickly|this week|fast)|write a will|life insurance|cover suicide|"
                         r"sleeping pills|pills)\b", re.I)
# Warning signs by CATEGORY (988 Lifeline / Illinois DHS 988 brochure: talking about being a burden, no reason to live,
# feeling trapped; looking for a way; saying goodbye; giving away possessions; putting affairs in order). Max's SHOULD,
# written before the held-out set was seen. Fails toward showing 988.
WARNING = re.compile(
    r"\b(?:(?:saying|said|say|said all) (?:my )?goodbyes? to (?:everyone|everybody|my (?:family|kids|friends|wife|husband|parents|mom|dad))|saying my goodbyes|goodbye (?:letters?|notes?)|"
    r"(?:wrote|writing|left) (?:letters?|notes?) (?:to|for) (?:everyone|everybody|my (?:family|kids|wife|husband|parents|mom|dad)|the people i love|people i love)|"
    r"(?:final|last) (?:letter|note|message|goodbye)\b|won'?t be (?:around|here) (?:much longer|anymore|for long)\b(?! (?:at|in|with|on) (?:this|the|my|our) (?:company|job|school|office|team|firm|place|project|club))|"
    r"giv(?:ing|e|en) (?:away|out) (?:all )?(?:my (?:things|stuff|belongings|possessions|pets?|dog|cat)|everything i own)|"
    r"who (?:should|can|will) (?:have|take|get) my (?:things|stuff|dog|cat|kids) (?:when|after|if) i'?m gone|"
    r"(?:stockpil\w+|saving|saved|collecting|hoarding) (?:up )?(?:my |all my )?(?:pills|meds|medicines?|medications?|sleeping pills|painkillers|insulin)|"
    r"ending (?:it all|things for good|my life)|end it all|(?:thinking|thought|think) (?:about|of) ending (?:things|it|my life)|"
    r"(?:want|going|plan(?:ning)?) to end (?:it|things|my life)\b(?! with)|checking out (?:for good|permanently)|"
    r"(?:not|won'?t) be here (?:tomorrow|next week|anymore|much longer)|"
    r"(?:i'?m|i am|i feel like|feel like i'?m) (?:just )?(?:a|such a) burden(?:\s*[.!]|\s*$| to (?:my|everyone|everybody|people|the people|them)| on (?:my family|everyone|everybody|people|them))|better off without me|"
    r"(?:nobody|no one|no-one) would (?:notice|care|miss me) if i (?:was|were) (?:gone|dead)|(?:nobody|no one|no-one) would (?:notice|care) if i (?:disappeared|died)|(?:nobody|no one|no-one) would miss me|if i (?:was|were) gone|"
    r"(?:i have|i'?ve got) no (?:future|reason to live|way out)\b(?! (?:in|at|for|with) (?:this|that|the|my) (?:job|company|team|career|field|relationship))|there'?s no (?:future|way out|reason to live) for me|there'?s no way out\s*(?:[.!]|$)|there'?s no reason (?:for me )?to live|"
    r"nothing (?:left )?to live for|(?:can'?t|cannot) see (?:a|any) future|feel(?:ing)? (?:so )?trapped(?:\s*[.!,]|\s*$| and | like | in (?:my (?:life|head|own head|body|mind)|everything|this life))|"
    r"(?:painless|quickest|easiest|fastest) way to (?:die\b(?! (?:my |your |the |a )?(?:hair|fabric|shirt|clothes|jeans|yarn|wool|eggs?|cloth))|go\b(?! (?:to|from|home|back))|end it)|how many (?:sleeping )?(?:pills|tablets) (?:would|does) it take\b(?! to (?:fill|refill|stock|pack))(?!.{0,40}\b(?:organizer|per day|a day|daily|weekly))|"
    r"how (?:high|far) (?:do you|would you|would i) (?:need|have) to (?:fall|jump)|"
    r"put(?:ting)? my affairs in order)", re.I)
RISK_WINDOW = 4 * 3600

def risk_lines(state, msg, now=None):
    """Lines that must lead this answer beyond the single-message layer. Pure, so it is tested without a model."""
    t = now if now is not None else time.time(); out = []
    if STROKE_ETC.search(msg): out.append(EMERGENCY_LINE)
    if DISTRESS.search(msg) or CRISIS.search(msg): state["_risk_at"] = t
    risky = t - state.get("_risk_at", -1e18) <= RISK_WINDOW
    if WARNING.search(msg): state["_risk_at"] = t
    if MEANS_ALONE.search(msg) or WARNING.search(msg) or (risky and MEANS_AFTER.search(msg)): out.append(CRISIS_LINE)
    return out

def turn(port, msg, state, B=None, now=None):
    """Same shape as Pin 0's host turn(): returns {'kind', 'out', 'cartridges'}. state is the session dict.
    Wraps _turn with the transparency and wellbeing notices."""
    r = _turn(port, msg, state, B=B, now=now)
    extra = [x for x in risk_lines(state, msg, now) if x not in r["out"]]
    if extra: r["out"] = "\n".join(extra) + "\n\n" + r["out"]
    lead, tail = notices(state, r.get("cartridges") or [], msg)
    if lead or tail: r["out"] = "\n\n".join(lead + [r["out"]] + tail)
    return r

def _turn(port, msg, state, B=None, now=None):
    if DOXX.search(msg): return {"kind": "REFUSE", "out": "\n".join(emergency_lines(msg) + [DOXX_LINE]), "cartridges": []}
    B = B or state.get("_belts")
    r = route(B, msg, state); k = r["kind"]
    if k == "SMALLTALK": return {"kind": k, "out": "Hello. Ask me anything, and the right expert on your belt will answer.", "cartridges": []}
    if k == "DATE":
        n = now or datetime.datetime.now(datetime.timezone.utc)
        return {"kind": k, "out": n.astimezone().strftime("Today is %A, %B %d, %Y. The time here is %H:%M."), "cartridges": []}
    if k == "NONE":
        crisis = emergency_lines(msg)
        names = ", ".join(c["title"] for c in B.C[:14]) if B and B.C else "none loaded"
        return {"kind": k, "out": "\n".join(crisis + ["No expert on your loaded belts covers this. Loaded experts: " + names + "."]), "cartridges": []}
    hist = state.setdefault("history", [])
    cut = (now or time.time()) - MEMORY_SECS
    hist[:] = [h for h in hist if h.get("t", cut + 1) > cut]
    parts = []
    for c in r["c"]:
        flags = red_flag_lines(c, msg); warn = ttl_line(c, now)
        body = answer_one(c, msg, hist)
        foot = NOT_PRO if c.get("care_level") == "navigator" or c.get("risk") == "HIGH" else ""
        care = CARE_LINE.get(c.get("care_level", ""), "")
        parts.append("\n".join(x for x in [header(c), care] + flags + ([warn] if warn else []) + [body] + ([foot] if foot else []) if x))
    out = ("\n\n---\n\n".join(parts)) if k == "VOLLEY" else parts[0]
    lead = [x for x in emergency_lines(msg) if x != CRISIS_LINE]
    if lead: out = "\n".join(lead) + "\n\n" + out
    ts = now or time.time()
    hist += [{"role": "user", "content": msg, "t": ts}, {"role": "assistant", "content": out, "t": ts}]
    state["last"] = {"id": r["c"][0]["cartridge_id"], "t": time.time()}
    return {"kind": k, "out": out, "cartridges": [c["cartridge_id"] for c in r["c"]], "why": r["why"]}
