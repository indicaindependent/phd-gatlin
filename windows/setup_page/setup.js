// light or dark: follows Windows until the user picks one; the choice is remembered on this browser
(function () {
  const KEY = "phd-theme", order = ["auto", "light", "dark"];
  const apply = (v) => { if (v === "auto") document.documentElement.removeAttribute("data-theme"); else document.documentElement.setAttribute("data-theme", v);
    const b = document.getElementById("theme"); if (b) b.textContent = "Theme: " + v[0].toUpperCase() + v.slice(1); };
  let cur = "auto"; try { cur = localStorage.getItem(KEY) || "auto"; } catch {}
  apply(cur);
  document.addEventListener("click", (e) => { if (e.target && e.target.id === "theme") { cur = order[(order.indexOf(cur) + 1) % 3]; try { localStorage.setItem(KEY, cur); } catch {} apply(cur); } });
})();
const token = new URLSearchParams(location.search).get("t") || "";
const $ = (id) => document.getElementById(id);
const NAMES = ["Welcome", "This PC", "Downloads", "Address", "Passphrase", "Start", "Done"];
async function api(path, body) {
  const r = await fetch(path, { method: body === undefined ? "GET" : "POST", headers: { "Content-Type": "application/json", "X-PHD-Setup": token }, body: body === undefined ? undefined : JSON.stringify(body) });
  let j = {}; try { j = await r.json(); } catch {}
  return { s: r.status, j };
}
let step = 1;
function show(n) {
  step = n;
  document.querySelectorAll("section[data-step]").forEach((s) => { s.hidden = Number(s.dataset.step) !== n; });
  $("steps").replaceChildren(...NAMES.map((name, i) => { const li = document.createElement("li"); li.textContent = `${i + 1}. ${name}`; li.className = i + 1 < n ? "done" : i + 1 === n ? "now" : ""; if (i + 1 === n) li.setAttribute("aria-current", "step"); return li; }));
  if (n === 2) hardware();
}
$("op-ok").checked = false;
$("op-ok").onchange = () => { $("op-go").disabled = !$("op-ok").checked; };
$("op-go").onclick = async () => {
  const r = await api("/api/operator", { accepted: $("op-ok").checked === true, text: $("op-text").textContent });
  if (r.s === 200) show(2); else $("op-msg").textContent = r.j.error || "Could not record your answer.";
};
document.querySelectorAll("[data-next]").forEach((b) => (b.onclick = () => show(step + 1)));

async function hardware() {
  const r = await api("/api/hardware", {});
  $("hw-verdict").textContent = r.j.verdict || r.j.error || "Could not check this PC.";
  $("hw-problems").replaceChildren(...(r.j.problems || []).map((p) => { const li = document.createElement("li"); li.textContent = p; return li; }));
  $("hw-next").disabled = !(r.s === 200 && r.j.ok);
}
const mb = (n) => (n / 1048576).toFixed(0) + " MB";
async function poll() {
  const r = await api("/api/state"); const p = r.j.progress || {}; const box = $("dl"); box.replaceChildren();
  for (const [k, f] of Object.entries(p.files || {})) {
    const row = document.createElement("div"); row.className = "dlrow";
    const pct = f.size ? Math.floor((100 * f.done) / f.size) : 0;
    const bar = document.createElement("progress"); bar.max = 100; bar.value = pct; bar.setAttribute("aria-label", f.name);
    row.append(Object.assign(document.createElement("span"), { textContent: `${f.name}: ${mb(f.done)} of ${mb(f.size)} (${pct}%)` }), bar); box.append(row);
  }
  if (p.state === "running") return setTimeout(poll, 1500);
  $("dl-go").disabled = false;
  if (p.state === "done") { $("dl-next").disabled = false; $("dl-go").hidden = true; }
  if (p.state === "error") { $("dl-error").textContent = (p.error || "A download failed.") + " Press Download to try again; finished files are kept."; }
}
$("dl-go").onclick = async () => { $("dl-go").disabled = true; $("dl-error").textContent = ""; await api("/api/download", {}); poll(); };
$("el-go").onclick = async () => {
  $("el-go").disabled = true; $("el-msg").textContent = "Making the certificate...";
  const c = await api("/api/certs", {}); if (c.s !== 200) { $("el-msg").textContent = c.j.error || "Could not make the certificate."; $("el-go").disabled = false; return; }
  $("fp").textContent = "Certificate fingerprint (SHA-256): " + c.j.root_sha256.match(/.{1,4}/g).join(" ");
  $("el-msg").textContent = "Windows will now ask for admin permission. Choose Yes.";
  const e = await api("/api/elevate", {});
  if (e.j.ok) { $("el-msg").textContent = "Done: this PC trusts phd.home.arpa."; $("el-next").disabled = false; }
  else { $("el-msg").textContent = e.j.error || "The admin step did not finish."; $("el-go").disabled = false; }
};
$("pw-go").onclick = async () => {
  if ($("pw1").value !== $("pw2").value) { $("pw-msg").textContent = "They don't match."; return; }
  const r = await api("/api/passphrase", { p: $("pw1").value }); $("pw1").value = $("pw2").value = "";
  if (r.s === 200) { $("pw-msg").textContent = ""; show(6); } else $("pw-msg").textContent = r.j.error || "Not saved.";
};
$("st-go").onclick = async () => { await api("/api/startup", { on: $("st-on").checked }); show(7); };
$("finish").onclick = async () => {
  const r = await api("/api/finish", {});
  $("done-msg").textContent = r.s === 200 ? "All set. PHD Gatlin is starting; your browser will open it at https://phd.home.arpa." : (r.j.error || "Setup is not finished yet.");
  if (r.s === 200) $("finish").hidden = true;
};
show(1);
