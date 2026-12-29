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
const STATE = { FRESH: ["\u25CF", "Fresh"], EXPIRING: ["\u25B2", "Expiring"], EXPIRED: ["\u25A0", "Expired"] };

// ---------------------------------------------------------------- sign in
async function boot() {
  const me = await api("/api/me");
  $("signin").hidden = me.s === 200; $("app").hidden = me.s !== 200;
  if (me.s === 200) { await loadBelts(); await loadDocs(); $("m").focus(); } else $("p").focus();
}
$("lf").onsubmit = async (e) => {
  e.preventDefault(); const r = await api("/api/login", { p: $("p").value }); $("p").value = "";
  if (r.s === 200) boot(); else $("lerr").textContent = r.j.error || "Could not sign in.";
};
$("out").onclick = async () => { localStorage.removeItem("phd-notes"); await api("/api/logout", {}); location.reload(); };

// ---------------------------------------------------------------- belts
function renderBelts(v) {
  const cs = v.cartridges || [];
  $("loaded").textContent = cs.length ? `${cs.length} experts loaded` : "Offline local AI tool";
  document.querySelector(".beltbar").hidden = !cs.length; $("reload").hidden = !cs.length;   // belts are an optional add-on
  const belt = $("belt"); belt.replaceChildren();
  for (const c of cs) {
    const [sym, word] = STATE[c.state] || ["?", c.state];
    const li = el("li", "round " + c.state.toLowerCase()); li.dataset.id = c.id;
    li.title = `${c.title}: ${c.purpose}\n${word}, refresh by ${c.expires}`;
    li.append(el("span", "slot", c.slot), el("span", "name", c.title), el("span", "st", `${sym} ${word}`));
    belt.append(li);
  }
  const expired = cs.filter((c) => c.state === "EXPIRED");
  $("beltwarn").hidden = !expired.length && !(v.errors || []).length;
  $("beltwarn").textContent = [expired.length ? `${expired.length} expert brief${expired.length > 1 ? "s have" : " has"} expired. ${expired.length > 1 ? "They still answer" : "It still answers"}. Connect to the internet and open PHD Gatlin to refresh them.` : "",
    ...(v.errors || []).map((e) => "Not loaded: " + e),
    ...((v.update && v.update.updated) || []).map((u) => `Updated ${u.belt_id} to ${u.version}.`),
    ...((v.update && v.update.notices) || [])].filter(Boolean).join(" ");
  if ((v.update && (v.update.updated || []).length) || (v.update && (v.update.notices || []).length)) $("beltwarn").hidden = false;
  const stacks = {}; for (const c of cs) (stacks[c.stack || "other"] ||= []).push(c);
  const box = $("stacks"); box.replaceChildren();
  for (const [s, list] of Object.entries(stacks).sort()) {
    box.append(el("h3", "", s.toUpperCase()));
    const ul = el("ul", "stack"); for (const c of list) ul.append(el("li", "", `${c.title}${c.risk === "HIGH" ? " (high risk)" : ""}`)); box.append(ul);
  }
}
async function loadBelts() { const r = await api("/api/belts"); if (r.s === 200) renderBelts(r.j); }
$("reload").onclick = async () => { const r = await api("/api/reload", {}); if (r.s === 200) renderBelts(r.j); };
function fire(ids) {
  for (const li of document.querySelectorAll(".round")) li.classList.toggle("fired", ids.includes(li.dataset.id));
}

// ---------------------------------------------------------------- chat
function addMsg(who, text, meta) {
  const box = el("div", "msg " + who);
  if (who === "a") {
    const lines = text.split("\n"); const head = lines[0];
    if (/^Round \d\d/.test(head)) { box.append(el("p", "head", head)); text = lines.slice(1).join("\n"); }
  }
  for (const para of text.split(/\n{2,}/)) box.append(el("p", "", para));
  if (who === "a" && meta) {
    const row = el("div", "row");
    const pin = el("button", "ghost small-btn", "Pin to notes");
    pin.onclick = () => { $("notes").value += ($("notes").value ? "\n\n" : "") + text.trim(); saveNotes(); };
    const doc = el("button", "ghost small-btn", "Make a document");
    doc.onclick = async () => { doc.disabled = true; const done = waiting("Writing your document..."); const r = await api("/api/make-doc", { text, kind: $("kind").value, experts: meta.cartridges || [] }, 200000); done(); doc.disabled = false; if (r.s === 200) { await loadDocs(); openDoc(r.j); } };
    row.append(pin, doc); box.append(row);
  }
  $("log").append(box); box.scrollIntoView({ block: "end" });
}
// ---------------------------------------------------------------- waiting: a spinner and a seconds counter, so a slow answer never looks like a blank one
function waiting(label) {
  const w = el("div", "wait"); w.setAttribute("role", "status");
  const sp = el("span", "spin"); sp.setAttribute("aria-hidden", "true");
  const t = el("span", "", label); const c = el("span", "secs", ""); c.setAttribute("aria-hidden", "true");
  w.append(sp, t, c); $("log").append(w); w.scrollIntoView({ block: "end" });
  const t0 = Date.now();
  const iv = setInterval(() => { const s = Math.round((Date.now() - t0) / 1000); c.textContent = s + " s" + (s >= 25 ? " (longer questions can take up to a minute)" : ""); }, 1000);
  return () => { clearInterval(iv); w.remove(); };
}
let BUSY = false;
function lock(on) { BUSY = on; $("send").disabled = on; $("m").readOnly = on; $("send").textContent = on ? "Working..." : "Ask"; }
const NO_ANSWER = "I couldn't finish that answer. Please ask again, or try a shorter question.";
$("cf").onsubmit = async (e) => {
  e.preventDefault(); if (BUSY) return; const m = $("m").value.trim(); if (!m) return;
  $("m").value = ""; addMsg("u", m); lock(true);
  const done = waiting("PHD Gatlin is thinking...");
  const r = await api("/api/chat", { m }, 200000); done(); lock(false);
  if (r.s === 200) { addMsg("a", (r.j.out || "").trim() || NO_ANSWER, r.j); fire(r.j.cartridges || []); }
  else if (r.s === 401) { boot(); return; }
  else if (r.s === 429) addMsg("a", "Still finishing your last question. Give it a moment, then ask again.");
  else if (r.s === 0) addMsg("a", "Couldn't reach PHD Gatlin on this computer. Check that it is still running, then ask again.");
  else addMsg("a", r.j.error || "Something went wrong. Please ask again.");
  if (r.s !== 200) $("m").value = m;   // hand the question back so nothing typed is lost
  $("m").focus();
};
$("m").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("cf").requestSubmit(); } });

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
