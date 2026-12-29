// light or dark: follows Windows until the user picks one; the choice is remembered on this browser
(function () {
  const KEY = "phd-theme", order = ["auto", "light", "dark"];
  const apply = (v) => { if (v === "auto") document.documentElement.removeAttribute("data-theme"); else document.documentElement.setAttribute("data-theme", v);
    const b = document.getElementById("theme"); if (b) b.textContent = "Theme: " + v[0].toUpperCase() + v.slice(1); };
  let cur = "auto"; try { cur = localStorage.getItem(KEY) || "auto"; } catch {}
  apply(cur);
  document.addEventListener("click", (e) => { if (e.target && e.target.id === "theme") { cur = order[(order.indexOf(cur) + 1) % 3]; try { localStorage.setItem(KEY, cur); } catch {} apply(cur); } });
})();
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
async function api(path, body, ms) {
  // ms: give up after this long; a network failure or timeout comes back as status 0, never an exception
  const ctl = new AbortController(); const tm = ms ? setTimeout(() => ctl.abort(), ms) : null;
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-PHD": "1" }, body: JSON.stringify(body) };
  opt.signal = ctl.signal;
  try { const r = await fetch(path, opt); let j = {}; try { j = await r.json(); } catch {} return { s: r.status, j }; }
  catch { return { s: 0, j: {} }; }
  finally { if (tm) clearTimeout(tm); }
}
window.addEventListener("error", (e) => { api("/api/client-error", { message: String(e.message || "error").slice(0, 300), where: String(e.filename || "").split("/").pop(), line: e.lineno || 0 }); });
window.addEventListener("unhandledrejection", (e) => { api("/api/client-error", { message: String((e.reason && e.reason.message) || e.reason || "rejection").slice(0, 300), where: "promise", line: 0 }); });
const STATE = { FRESH: ["\u25CF", "Fresh"], EXPIRING: ["\u25B2", "Expiring"], EXPIRED: ["\u25A0", "Expired"] };

// ---------------------------------------------------------------- sign in
async function boot() {
  const me = await api("/api/me");
  $("signin").hidden = me.s === 200; $("app").hidden = me.s !== 200;
  if (me.s === 200) { await loadBelts(); await loadStatus(); await loadDocs(); $("m").focus(); } else $("p").focus();
}
$("lf").onsubmit = async (e) => {
  e.preventDefault(); const r = await api("/api/login", { p: $("p").value }); $("p").value = "";
  if (r.s === 200) boot(); else $("lerr").textContent = r.j.error || "Could not sign in.";
};
$("out").onclick = async () => { localStorage.removeItem("phd-notes"); await api("/api/logout", {}); location.reload(); };

// ---------------------------------------------------------------- belts and the drum
let VIEW = { cartridges: [] }; let ACTIVE = []; let PIN = null; const DETAIL = new Map();
const shortTitle = (t) => String(t || "").replace(/^Belt \d+:\s*/, "");
const SVG = "http://www.w3.org/2000/svg";
const svg = (tag, at) => { const e = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(at || {})) e.setAttribute(k, v); return e; };
function renderBelts(v) {
  VIEW = v; const cs = v.cartridges || []; const n = new Set(cs.map((c) => c.belt)).size;
  $("loaded").textContent = cs.length ? `${cs.length} experts on ${n} belt${n === 1 ? "" : "s"}` : "General answers, no belts on";
  if (PIN && !cs.some((c) => c.id === PIN.id)) setPin(null);
  showNotices(v.notices || []);
  const expired = cs.filter((c) => c.state === "EXPIRED"); const up = v.update || {};
  const warn = [expired.length ? `${expired.length} expert brief${expired.length > 1 ? "s have" : " has"} expired. ${expired.length > 1 ? "They still answer" : "It still answers"}. Connect to the internet and open PHD Gatlin to refresh.` : "",
    ...(v.errors || []).map((e) => "Not loaded: " + e), ...(up.updated || []).map((u) => `Updated ${u.belt_id} to ${u.version}.`), ...(up.notices || [])].filter(Boolean).join(" ");
  $("beltwarn").hidden = !warn; $("beltwarn").textContent = warn;
}
async function loadBelts() { const r = await api("/api/belts"); if (r.s === 200) renderBelts(r.j); }
$("reload").onclick = async () => { DETAIL.clear(); const r = await api("/api/reload", {}); if (r.s === 200) { renderBelts(r.j); await loadStatus(); } };

// The drum: one chamber per belt. It turns while an expert is being chosen, and the chosen belt's chamber lights up.
function drawDrum(belts) {
  const s = $("drumart"); s.replaceChildren(); const n = Math.max(belts.length, 6); const R = 74, r = Math.min(21, 200 / n);
  s.append(svg("circle", { cx: 110, cy: 110, r: 104, class: "d-body" }), svg("circle", { cx: 110, cy: 110, r: 32, class: "d-hub" }));
  const g = svg("g", { class: "d-turn" }); s.append(g);
  for (let i = 0; i < n; i += 1) {
    const a = (i / n) * 2 * Math.PI - Math.PI / 2; const x = 110 + R * Math.cos(a), y = 110 + R * Math.sin(a); const b = belts[i];
    const c = svg("circle", { cx: x, cy: y, r, class: "d-ch" + (b ? (b.on && b.ok ? " on" : " off") : "") + (b && ACTIVE.includes(b.id) ? " fired" : "") });
    if (b) { const t = svg("title"); t.textContent = shortTitle(b.title); c.append(t); c.addEventListener("click", () => openBelt(b.id));
      const tx = svg("text", { x, y: y + 6, class: "d-n" + (b.on ? "" : " off") + (ACTIVE.includes(b.id) ? " fired" : "") }); tx.textContent = i + 1; g.append(c, tx); } else g.append(c);
  }
  const on = belts.filter((b) => b.on && b.ok); const hub = svg("text", { x: 110, y: 108, class: "d-hubn" }); hub.textContent = on.length; const h2 = svg("text", { x: 110, y: 126, class: "d-hubt" }); h2.textContent = "on"; s.append(hub, h2);
}
function renderDrum() {
  const belts = STATUS.belts || []; drawDrum(belts); const ul = $("beltlist"); ul.replaceChildren();
  $("drum-empty").hidden = belts.length > 0; $("drum-tools").hidden = !belts.length; $("find-wrap").hidden = !(VIEW.cartridges || []).length;
  belts.forEach((b, i) => {
    const li = el("li", "belt" + (b.on ? "" : " isoff") + (ACTIVE.includes(b.id) ? " fired" : ""));
    const open = el("button", "belt-open"); open.setAttribute("aria-label", `${shortTitle(b.title)}: see its experts`);
    const name = el("span", "belt-name", shortTitle(b.title)); const sub = el("span", "belt-sub", b.ok ? (ACTIVE.includes(b.id) ? "Answered last" : b.on ? `${b.experts} experts` : "Off") : "Not loaded");
    open.append(el("span", "belt-no", String(i + 1)), name, sub); open.onclick = () => openBelt(b.id);
    const sw = el("button", "switch"); sw.setAttribute("role", "switch"); sw.setAttribute("aria-checked", String(!!b.on)); sw.setAttribute("aria-label", `Use ${shortTitle(b.title)}`); sw.append(el("span", "knob"));
    sw.disabled = !b.ok; sw.onclick = () => setBelts([b.id], !b.on, sw); li.append(open, sw); ul.append(li);
  });
  findExperts();
}
async function setBelts(ids, on, btn) {
  if (BUSY) { $("beltmsg").textContent = "Wait for the current answer to finish, then change belts."; return; }
  if (btn) btn.disabled = true; $("beltmsg").textContent = on ? "Loading..." : "Unloading...";
  const r = await api("/api/belts/set", { ids, on }, 120000); $("beltmsg").textContent = r.s === 200 ? "" : (r.j.error || "Could not change that belt.");
  if (r.s === 200) { STATUS = { ...STATUS, ...r.j }; renderBelts(r.j.view); } renderDrum();
}
$("all-on").onclick = () => setBelts((STATUS.belts || []).filter((b) => b.ok).map((b) => b.id), true);
$("all-off").onclick = () => setBelts((STATUS.belts || []).map((b) => b.id), false);
function findExperts() {
  const q = $("find").value.trim().toLowerCase(); const ul = $("found"); ul.replaceChildren(); $("beltlist").hidden = !!q; if (!q) return;
  const hits = (VIEW.cartridges || []).filter((c) => (c.title + " " + c.purpose + " " + c.belt_title).toLowerCase().includes(q)).slice(0, 12);
  if (!hits.length) ul.append(el("li", "small", "No expert matches that."));
  for (const c of hits) { const li = el("li"); const b = el("button", "found-b"); b.append(el("b", "", c.title), el("span", "small", shortTitle(c.belt_title))); b.onclick = () => openBelt(c.belt, c.id); li.append(b); ul.append(li); }
}
$("find").oninput = findExperts;

// The belt window: the belt, its 14 experts, and one expert in full
async function openBelt(id, expert) {
  const d = $("beltdlg"); const box = $("beltbody");
  if (!DETAIL.has(id)) { box.replaceChildren(el("p", "small", "Opening...")); if (!d.open) d.showModal(); const r = await api("/api/belts/" + id); if (r.s !== 200) { box.replaceChildren(el("p", "err", r.j.error || "Could not open this belt.")); return; } DETAIL.set(id, r.j); }
  const b = DETAIL.get(id); if (!d.open) d.showModal(); const x = expert && b.experts.find((e) => e.id === expert); x ? showExpert(b, x) : showBelt(b);
}
function showBelt(b) {
  const live = (STATUS.belts || []).find((x) => x.id === b.id) || b; const box = $("beltbody"); $("beltdlg-h").textContent = shortTitle(b.title);
  const g = el("div", "xgrid");
  for (const e of b.experts) { const [sym, word] = STATE[e.state] || ["?", e.state]; const c = el("button", "xcard" + (LASTX.includes(e.id) ? " fired" : "")); c.append(el("span", "xno", e.slot), el("b", "", e.title), el("span", "xp", e.purpose.split(/\. Nearest not-this/)[0]), el("span", "xs " + e.state.toLowerCase(), `${sym} ${word}`)); c.onclick = () => showExpert(b, e); g.append(c); }
  const row = el("div", "row dlgrow"); const t = el("button", "ghost", live.on ? "Turn off" : "Turn on"); t.onclick = async () => { await setBelts([b.id], !live.on); showBelt(b); };
  const rm = el("button", "ghost danger", "Remove from this PC"); rm.onclick = async () => { if (!confirm(`Remove "${shortTitle(b.title)}" from this PC? You can add it again from its zip.`)) return; const r = await api("/api/belts/remove", { id: b.id }); if (r.s === 200) { DETAIL.delete(b.id); $("beltdlg").close(); renderBelts(r.j.view); await loadStatus(); } $("beltmsg").textContent = r.s === 200 ? `Removed ${shortTitle(b.title)}.` : (r.j.error || "Could not remove it."); };
  row.append(t, rm); box.replaceChildren(el("p", "small", `${b.experts.length} experts. Version ${b.version || "not given"}. ${live.on ? "On: these experts can answer." : "Off: these experts won't answer."} Pick one to see what it covers.`), g, row); box.scrollTop = 0;
}
function showExpert(b, e) {
  const box = $("beltbody"); $("beltdlg-h").textContent = e.title; const back = el("button", "link", "Back to " + shortTitle(b.title)); back.onclick = () => showBelt(b);
  const list = (h, a) => { const s = el("section", "xsec"); s.append(el("h3", "", h)); const u = el("ul", "chips"); for (const t of a) u.append(el("li", "", t)); s.append(u); return s; };
  const ask = el("button", "", "Ask this expert"); const on = (VIEW.cartridges || []).some((c) => c.id === e.id); ask.disabled = !on; ask.onclick = () => { setPin(e); $("beltdlg").close(); $("m").focus(); };
  const src = el("section", "xsec"); if (e.sources.length) { src.append(el("h3", "", "Sources")); const u = el("ul", "srcs"); for (const s of e.sources) u.append(el("li", "", typeof s === "string" ? s : [s.id, s.title || s.name, s.url].filter(Boolean).join(" . "))); src.append(u); }
  const det = el("details", "xsec"); det.append(el("summary", "", "Read the full brief"), el("pre", "brief", e.brief.replace(/^---[\s\S]*?---\s*/, "")));
  const row = el("div", "row dlgrow"); row.append(ask); if (!on) row.append(el("span", "small", "Turn this belt on to ask it."));
  box.replaceChildren(back, el("p", "xlead", e.purpose), row, list("Covers", e.covers), list("Doesn't cover", e.not_covered), list("Words that point here", e.signals), src, det, el("p", "small", `Brief fresh until ${e.expires}.`)); box.scrollTop = 0;
}
$("beltdlg-close").onclick = () => $("beltdlg").close();
$("beltdlg").addEventListener("click", (e) => { if (e.target === $("beltdlg")) $("beltdlg").close(); });
function setPin(e) { PIN = e ? { id: e.id, title: e.title } : null; $("pin").hidden = !PIN; $("pin-name").textContent = PIN ? PIN.title : ""; }
$("pin-x").onclick = () => setPin(null);

// ---------------------------------------------------------------- status, notices, adding belts, quit
function showNotices(list) { const n = $("notices"); n.textContent = list.join(" "); n.hidden = !list.length; }
let STATUS = {}; let EMBED_IV = null; let ENGINE_IV = null;
async function loadStatus() {
  const r = await api("/api/status"); if (r.s !== 200) return; STATUS = r.j; $("quit").hidden = !r.j.can_quit;
  const extra = []; const ec = r.j.engine_check || {}; const run = ec.status === "running"; const er = r.j.engine_result || {};
  if (run) extra.push(`Testing your graphics: ${ec.step || ""}${ec.size ? " " + Math.round((100 * (ec.done || 0)) / ec.size) + "%" : ""}. Answers wait until this finishes.`);
  else if (ec.status === "done" && ec.message) extra.push(ec.message);
  else if (r.j.engine_offer) extra.push(r.j.engine_offer.verdict || "");
  showNotices([...(r.j.notices || []), ...extra].filter(Boolean));
  $("engine-btn").hidden = !(r.j.can_check_engine && (r.j.engine_offer || er.tested) && !run); $("engine-btn").textContent = er.tested ? "Test my graphics again" : "Test my graphics";
  $("engine-now").textContent = { cpu: "AI runs on: processor", vulkan: "AI runs on: your graphics", cuda: "AI runs on: NVIDIA graphics" }[r.j.engine] || ""; $("ver").textContent = "Version " + (r.j.version || "");
  if (run && !ENGINE_IV) ENGINE_IV = setInterval(async () => { await loadStatus(); if ((STATUS.engine_check || {}).status !== "running") { clearInterval(ENGINE_IV); ENGINE_IV = null; } }, 3000);
  renderDrum(); renderEmbed(r.j.embed || {});
}
$("engine-btn").onclick = async () => { if (!confirm("Test your graphics now? It may download about 31 MB, restarts the AI model and takes a few minutes. Answers wait until it finishes.")) return; await api("/api/engine/check", {}); loadStatus(); };
function renderEmbed(e) {
  const m = $("embedmsg"); const st = e.status || ""; const pct = e.size ? Math.round((100 * (e.done || 0)) / e.size) : 0; const bar = $("embedbar"); bar.hidden = st !== "downloading"; bar.value = pct;
  m.textContent = st === "downloading" ? `One-time download: the small model that matches questions to experts, ${pct}%` : st === "starting" ? "Getting your experts ready..." : st === "error" ? "The matching model download failed: " + (e.error || "") + " Try again, or save a log for support." : "";
  $("embed-dl").hidden = !(st === "error" || (STATUS.notices || []).some((x) => x.includes("Download routing model")));
  if ((st === "downloading" || st === "starting") && !EMBED_IV) EMBED_IV = setInterval(async () => { await loadStatus(); if (!["downloading", "starting"].includes((STATUS.embed || {}).status)) { clearInterval(EMBED_IV); EMBED_IV = null; await loadBelts(); renderDrum(); } }, 2000);
}
$("embed-dl").onclick = async () => { await api("/api/embedder/download", {}); loadStatus(); };
async function addZips(list) {
  const files = [...list].filter((f) => /\.zip$/i.test(f.name)); const done = [], failed = []; if (!files.length) { $("beltmsg").textContent = "Belts come as .zip files. Don't unzip them."; return; }
  for (const [i, f] of files.entries()) {
    $("beltmsg").textContent = `Checking ${f.name} (${i + 1} of ${files.length})...`;
    const b64 = await new Promise((ok) => { const rd = new FileReader(); rd.onload = () => ok(String(rd.result).split(",")[1] || ""); rd.onerror = () => ok(""); rd.readAsDataURL(f); });
    const r = await api("/api/belts/add", { zip_b64: b64 }, 300000); if (r.s === 200) done.push(...r.j.added, ...r.j.replaced); else failed.push(`${f.name}: ${r.j.error || "could not add it"}`);
  }
  DETAIL.clear(); await loadBelts(); await loadStatus();
  const name = (id) => shortTitle(((STATUS.belts || []).find((b) => b.id === id) || {}).title || id); $("beltmsg").textContent = [done.length ? `Added: ${done.map(name).join(", ")}.` : "", ...failed].filter(Boolean).join(" ");
}
$("beltzip").onchange = async (ev) => { await addZips(ev.target.files); ev.target.value = ""; };
$("add-btn").onclick = () => $("beltzip").click();
const dz = $("drum"); dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("drop"); }); dz.addEventListener("dragleave", () => dz.classList.remove("drop")); dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("drop"); addZips(e.dataTransfer.files); });
$("quit").onclick = async () => {
  if (!confirm("Quit PHD Gatlin? This stops its AI model and frees the computer's memory.")) return;
  const r = await api("/api/quit", {}); if (r.s === 200) document.body.replaceChildren(el("p", "card quitmsg", "PHD Gatlin has quit. You can close this tab. Open it again from the Start menu."));
};

// ---------------------------------------------------------------- answers: a small, safe Markdown view (builds elements, never HTML from text)
function inline(p, t) { for (const part of String(t).split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/)) { if (/^\*\*.+\*\*$/.test(part)) p.append(el("b", "", part.slice(2, -2))); else if (/^`.+`$/.test(part)) p.append(el("code", "", part.slice(1, -1))); else if (part) p.append(document.createTextNode(part)); } return p; }
const isRule = (s) => { const t = String(s || "").trim(); return t.includes("-") && /^[\s:|-]+$/.test(t); };   // a table's divider line; one simple pattern, so a long run of spaces can't freeze the page
function md(text) {
  const out = document.createDocumentFragment(); const L = String(text).split("\n"); let i = 0; let para = [];
  const flush = () => { if (para.length) { out.append(inline(el("p"), para.join("\n"))); para = []; } }; const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  while (i < L.length) {
    const l = L[i]; let m;
    if (/^\s*```/.test(l)) { flush(); const c = []; i += 1; while (i < L.length && !/^\s*```/.test(L[i])) c.push(L[i++]); i += 1; const w = el("div", "code"); const cp = el("button", "ghost small-btn", "Copy"); cp.onclick = async () => { try { await navigator.clipboard.writeText(c.join("\n")); cp.textContent = "Copied"; } catch { cp.textContent = "Couldn't copy"; } }; w.append(el("pre", "", c.join("\n")), cp); out.append(w); continue; }
    if (!l.trim()) { flush(); i += 1; continue; }
    if ((m = l.match(/^\s*(#{1,6})\s+(.*)/))) { flush(); out.append(inline(el("h4"), m[2])); i += 1; continue; }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(l)) { flush(); out.append(el("hr")); i += 1; continue; }
    if (/^\s*\|.*\|/.test(l) && isRule(L[i + 1])) { flush(); const w = el("div", "tw"); const t = el("table"); const h = el("tr"); for (const c of cells(l)) h.append(inline(el("th"), c)); t.append(h); i += 2; while (i < L.length && /^\s*\|/.test(L[i])) { const r = el("tr"); for (const c of cells(L[i])) r.append(inline(el("td"), c)); t.append(r); i += 1; } w.append(t); out.append(w); continue; }
    const re = /^(\s*)([-*•]|\d+[.)])\s+(.*)/;
    if ((m = l.match(re))) {   // lists, with sub-points kept inside their step so the step numbers stay right
      flush(); const num = (k) => /\d/.test(k[2]);
      const build = (ind) => {
        const first = L[i].match(re), ord = num(first), u = el(ord ? "ol" : "ul"); let li = null; if (ord) u.start = parseInt(first[2], 10);
        while (i < L.length) {
          const k = L[i].match(re);
          if (!L[i].trim()) { const nx = (L[i + 1] || "").match(re); if (nx && (nx[1].length > ind + 1 || (nx[1].length >= ind && num(nx) === ord))) { i += 1; continue; } break; }
          if (!k) { if (li && /^\s{2,}\S/.test(L[i]) && !/^\s*```/.test(L[i])) { li.append(el("br")); inline(li, L[i].trim()); i += 1; continue; } break; }
          if (li && k[1].length > ind + 1) { li.append(build(k[1].length)); continue; }
          if (k[1].length < ind || num(k) !== ord) break;
          li = inline(el("li"), k[3]); u.append(li); i += 1;
        }
        return u;
      };
      out.append(build(m[1].length)); continue;
    }
    para.push(l); i += 1;
  }
  flush(); return out;
}
let LASTX = [];
function fire(ids) { LASTX = ids; ACTIVE = [...new Set((VIEW.cartridges || []).filter((c) => ids.includes(c.id)).map((c) => c.belt))]; renderDrum(); const f = document.querySelector("#beltlist .fired"), ul = $("beltlist"); if (f) ul.scrollTop += f.getBoundingClientRect().top - ul.getBoundingClientRect().top; }

// ---------------------------------------------------------------- chat
function addMsg(who, text, meta, into) {
  const box = into || el("div", "msg " + who); box.replaceChildren(); let raw = text;
  if (who === "a") {
    const m = text.match(/^([\s\S]*?)(Round \d\d \. [\s\S]*)$/); const lead = m && m[1].length < 1200 ? m[1].trim() : ""; if (m && (lead || !m[1])) { if (lead) box.append(el("p", "small", lead)); text = m[2]; }
    for (const [n, part] of text.split(/\n\n---\n\n(?=Round \d\d \. )/).entries()) {
      const lines = part.split("\n"); const h = lines[0].match(/^Round (\d\d) \. (.*?) \| (.*)$/); let body = part;
      if (h) { if (n) box.append(el("hr")); const c = meta && (VIEW.cartridges || []).find((x) => x.id === (meta.cartridges || [])[n]); const hd = el("button", "head"); hd.append(el("b", "", h[2]), el("span", "", c ? shortTitle(c.belt_title) : h[3])); if (c) hd.onclick = () => openBelt(c.belt, c.id); else hd.disabled = true; box.append(hd); body = lines.slice(1).join("\n"); }
      const care = body.match(/^((?:Tool|Coach|Navigator) brief: [^\n]*)\n([\s\S]*)$/); if (care) body = care[2]; box.append(md(body)); if (care) box.append(el("p", "small", care[1]));
    }
    raw = text.replace(/^Round [^\n]*\n/gm, "");
  } else for (const para of text.split(/\n{2,}/)) box.append(el("p", "", para));
  if (who === "a" && meta) {
    const row = el("div", "row"); if (meta.cut) { box.append(el("p", "small", "This answer reached its length limit.")); const go = el("button", "small-btn", "Continue"); go.onclick = () => { go.remove(); ask("Continue exactly where you stopped.", (meta.cartridges || [])[0]); }; row.append(go); }
    const copy = el("button", "ghost small-btn", "Copy"); copy.onclick = async () => { try { await navigator.clipboard.writeText(raw.trim()); copy.textContent = "Copied"; setTimeout(() => { copy.textContent = "Copy"; }, 1500); } catch { copy.textContent = "Couldn't copy"; } };
    const pin = el("button", "ghost small-btn", "Pin to notes"); pin.onclick = () => { $("notes").value += ($("notes").value ? "\n\n" : "") + raw.trim(); saveNotes(); pin.textContent = "Pinned"; };
    const doc = el("button", "ghost small-btn", "Make a document");
    doc.onclick = async () => { doc.disabled = true; const done = waiting("Writing your document..."); const r = await api("/api/make-doc", { text: raw, kind: $("kind").value, experts: meta.cartridges || [] }, 300000); done(); doc.disabled = false; if (r.s === 200) { await loadDocs(); openDoc(r.j); } else addMsg("a", r.j.error || "Couldn't make that document. Please try again."); };
    row.append(copy, pin, doc); if (meta.seconds) row.append(el("span", "small", `${meta.seconds} s`)); box.append(row);
  }
  if (!into) { $("log").append(box); $("empty").hidden = true; stick(true); } return box;
}
const LOGBOX = $("log"); const stick = (force) => { if (force || LOGBOX.scrollHeight - LOGBOX.scrollTop - LOGBOX.clientHeight < 160) LOGBOX.scrollTop = LOGBOX.scrollHeight; };
// waiting: the spinner, the seconds, and what is really happening right now
function waiting(label) {
  const w = el("div", "wait"); w.setAttribute("role", "status"); const sp = el("span", "spin"); sp.setAttribute("aria-hidden", "true"); const mid = el("div", "wmid"); const t = el("b", "", label); const s = el("span", "small", ""); const pr = el("progress"); pr.max = 100; pr.hidden = true; const c = el("span", "secs", ""); c.setAttribute("aria-hidden", "true");
  mid.append(t, s, pr); w.append(sp, mid, c); $("log").append(w); stick(true); const t0 = Date.now(); const iv = setInterval(() => { c.textContent = Math.round((Date.now() - t0) / 1000) + " s"; }, 500);
  const done = () => { clearInterval(iv); w.remove(); }; done.set = (a, b, pct) => { if (t.textContent !== a) t.textContent = a; if (s.textContent !== (b || "")) s.textContent = b || ""; pr.hidden = pct === undefined; if (pct !== undefined) pr.value = pct; }; return done;
}
let BUSY = false; let CTL = null;
function lock(on) { BUSY = on; $("send").hidden = on; $("stop").hidden = !on; $("m").readOnly = on; $("drumart").classList.remove("turn"); }
const NO_ANSWER = "I couldn't finish that answer. Please ask again, or try a shorter question.";
$("stop").onclick = () => { if (CTL) CTL.abort(); };
async function ask(m, expert) {
  if (BUSY) return; addMsg("u", m); lock(true); const wait = waiting("Sending your question..."); let who = "", live = null, text = "", paint = 0, fin = null, err = "", stopped = false, status = 0; CTL = new AbortController();
  const step = (o) => {
    if (o.stage === "routing") { $("drumart").classList.add("turn"); wait.set("Finding the right expert", `Comparing your question with ${o.experts} experts`); }
    else if (o.stage === "choosing") wait.set("Choosing between close matches", o.between.join(", "));
    else if (o.stage === "chosen") { $("drumart").classList.remove("turn"); who = o.experts.map((e) => e.title).join(" and "); if (o.experts.length) fire(o.experts.map((e) => e.id)); wait.set(who ? `Chosen: ${who}` : "Answering without a belt", who ? "Opening its brief" : "No expert needed for this one"); }
    else if (o.stage === "reading") wait.set(who ? `${who} is reading its brief` : "Reading your question", "The AI model is already loaded. This is the slow part on a PC without a fast graphics card.", o.pct);
    else if (o.stage === "thinking") wait.set(who ? `${who} is thinking` : "Thinking it through", "Working out the answer before writing");
    else if (o.stage === "next") { text += "\n\n---\n\n"; wait.set(`Now asking ${o.title}`, ""); }
    else if (o.stage === "writing") { if (!live) { live = el("div", "msg a live"); $("log").insertBefore(live, $("log").querySelector(".wait")); } text += o.delta; wait.set("Writing", who); if (!paint) paint = setTimeout(() => { paint = 0; if (live && !fin) { live.replaceChildren(md(text)); stick(); } }, 120); }
    else if (o.stage === "done") fin = o; else if (o.stage === "error") err = o.error;
  };
  try {
    const r = await fetch("/api/chat", { method: "POST", signal: CTL.signal, headers: { "Content-Type": "application/json", "X-PHD": "1" }, body: JSON.stringify({ m, stream: true, think: $("think").checked, expert: expert || (PIN && PIN.id) || "" }) }); status = r.status;
    if (r.ok) { const rd = r.body.getReader(), dec = new TextDecoder(); let buf = ""; for (;;) { const { value, done } = await rd.read(); if (done) break; buf += dec.decode(value, { stream: true }); let k; while ((k = buf.indexOf("\n")) >= 0) { const l = buf.slice(0, k); buf = buf.slice(k + 1); if (l.trim()) step(JSON.parse(l)); } } }
    else { try { err = (await r.json()).error || ""; } catch {} }
  } catch { stopped = CTL.signal.aborted; }
  clearTimeout(paint); wait(); lock(false); CTL = null;
  if (fin) { addMsg("a", (fin.out || "").trim() || NO_ANSWER, fin, live || undefined); if (live) live.classList.remove("live"); fire(fin.cartridges || []); stick(); }
  else if (stopped) { if (live) { live.classList.remove("live"); live.replaceChildren(md(text), el("p", "small", "You stopped this answer.")); } else addMsg("a", "Stopped."); $("m").value = m; }
  else if (status === 401) { boot(); return; }
  else { if (live) live.remove(); addMsg("a", status === 429 ? "Still finishing your last question. Give it a moment, then ask again." : status === 0 ? "Couldn't reach PHD Gatlin on this computer. Check that it is still running, then ask again." : err || "The answer stopped early. Please ask again."); $("m").value = m; }
  $("m").focus();
}
$("cf").onsubmit = (e) => { e.preventDefault(); const m = $("m").value.trim(); if (!m || BUSY) return; $("m").value = ""; ask(m); };
$("m").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("cf").requestSubmit(); } });
$("think").checked = localStorage.getItem("phd-think") === "1"; $("think").onchange = () => localStorage.setItem("phd-think", $("think").checked ? "1" : "0");

// ---------------------------------------------------------------- notes (kept in this browser)
$("notes").value = localStorage.getItem("phd-notes") || "";
let nt; function saveNotes() { clearTimeout(nt); nt = setTimeout(() => { localStorage.setItem("phd-notes", $("notes").value); $("notes-saved").textContent = "Notes saved on this PC."; }, 400); }
$("notes").addEventListener("input", saveNotes);
$("notes-doc").onclick = async () => {
  const text = $("notes").value.trim(); if (!text) return;
  const done = waiting("Writing your document..."); const r = await api("/api/make-doc", { text, kind: $("kind").value }, 200000); done(); if (r.s === 200) { await loadDocs(); openDoc(r.j); }
};

// ---------------------------------------------------------------- documents
async function loadDocs() {
  const r = await api("/api/docs"); const ul = $("docs"); ul.replaceChildren();
  for (const d of (r.j.docs || [])) {
    const li = el("li"); const b = el("button", "link", d.title); b.onclick = async () => { const g = await api("/api/docs/" + d.id); if (g.s === 200) openDoc(g.j); };
    li.append(b, el("span", "small", " " + d.type)); ul.append(li);
  }
}
let CUR = null;
function secEl(s) {
  const wrap = el("section", "sec");
  const h = el("input", "sec-h"); h.value = s.heading || ""; h.placeholder = "Heading"; h.setAttribute("aria-label", "Section heading");
  const b = el("textarea", "sec-b"); b.value = s.body || ""; b.rows = Math.max(3, (s.body || "").split("\n").length + 1); b.setAttribute("aria-label", "Section text");
  const pv = el("div", "sec-print"); pv.append(el("h2", "", s.heading || ""), ...String(s.body || "").split(/\n{2,}/).map((t) => el("p", "", t)));
  const sync = () => { pv.replaceChildren(el("h2", "", h.value), ...b.value.split(/\n{2,}/).map((t) => el("p", "", t))); };
  h.oninput = b.oninput = sync;
  wrap.append(h, b, pv); return wrap;
}
function openDoc(d) {
  CUR = d; $("app").hidden = true; $("doc").hidden = false;
  $("doc-title").value = d.title; $("doc-meta").textContent = `${d.type} . updated ${d.updated_at}${(d.experts || []).length ? " . from " + d.experts.join(", ") : ""}`;
  $("doc-secs").replaceChildren(...(d.sections || []).map(secEl)); $("doc-status").textContent = "";
}
function readDoc() {
  return { ...CUR, title: $("doc-title").value, sections: [...document.querySelectorAll("#doc-secs .sec")].map((s) => ({ heading: s.querySelector(".sec-h").value, body: s.querySelector(".sec-b").value })) };
}
$("doc-add").onclick = () => $("doc-secs").append(secEl({ heading: "", body: "" }));
$("doc-save").onclick = async () => { const r = await api("/api/docs", readDoc()); if (r.s === 200) { CUR = r.j; $("doc-status").textContent = "Saved."; loadDocs(); } else $("doc-status").textContent = r.j.error || "Not saved."; };
$("doc-back").onclick = () => { $("doc").hidden = true; $("app").hidden = false; };
$("doc-del").onclick = async () => {
  if (!confirm("Delete this document from this PC?")) return;
  await api("/api/docs/delete", { id: CUR.id }); $("doc").hidden = true; $("app").hidden = false; loadDocs();
};
function toMd(d) { return `# ${d.title}\n\n` + d.sections.map((s) => (s.heading ? `## ${s.heading}\n\n` : "") + s.body).join("\n\n") + "\n"; }
function esc(s) { return s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]); }
function toHtml(d) {
  return `<!doctype html><meta charset="utf-8"><title>${esc(d.title)}</title><style>body{font:17px/1.6 Georgia,serif;max-width:44rem;margin:2rem auto;padding:0 1rem}h1{font-size:1.8rem}</style><h1>${esc(d.title)}</h1>` +
    d.sections.map((s) => (s.heading ? `<h2>${esc(s.heading)}</h2>` : "") + s.body.split(/\n{2,}/).map((p) => `<p>${esc(p)}</p>`).join("")).join("") + "\n";
}
function download(name, text, type) { const a = el("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); }
const fname = (d) => (d.title || "document").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "document";
$("doc-md").onclick = () => { const d = readDoc(); download(fname(d) + ".md", toMd(d), "text/markdown"); };
$("doc-html").onclick = () => { const d = readDoc(); download(fname(d) + ".html", toHtml(d), "text/html"); };
$("doc-print").onclick = () => { document.title = readDoc().title; window.print(); };

boot();
