"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtSize = (s) => s.replace("x", " × ") + " mm";

let token = localStorage.getItem("labelprint.token") || "";
const setTokenCookie = () => token && (document.cookie = `labelprint_token=${encodeURIComponent(token)}; path=/; SameSite=Strict; max-age=31536000`);
setTokenCookie();
let cfg = null;          // settings + last /api/status; cfg.online is undefined until the printer was asked
let profiles = {};
let upload = null;       // {id, pages}
let crop = null;         // [x0, y0, x1, y1] as page fractions

// ------------------------------------------------------------------ helpers
let toastTimer;
function toast(msg, kind = "good") {
  const t = $("toast");
  t.textContent = msg;
  t.className = "show " + kind;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ""), 3800);
}

async function api(path, { method = "GET", json, body, raw } = {}) {
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  if (json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(json); }
  const r = await fetch(path, { method, headers, body });
  if (r.status === 401) {
    const t = prompt("This server requires an API token:");
    if (t) { token = t; localStorage.setItem("labelprint.token", t); setTokenCookie(); return api(path, { method, json, body, raw }); }
  }
  if (raw && r.ok) return r;
  let data = {};
  try { data = await r.json(); } catch { /* not JSON */ }
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}

async function busy(btn, fn) {
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spin"></span>';
  try { return await fn(); }
  catch (e) { toast(e.message, "err"); }
  finally { btn.disabled = false; btn.innerHTML = old; }
}

const printed = (r) => toast(r.result === "dry-run" ? "No printer configured – nothing was printed" : "Sent to printer ✓", r.result === "dry-run" ? "err" : "good");

// ------------------------------------------------------------------ tabs
function showTab(name) {
  document.querySelectorAll("#tabs button").forEach((b) => {
    b.classList.toggle("on", b.dataset.tab === name);
    if (b.dataset.tab === name) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
  document.querySelectorAll("main > section").forEach((s) => s.classList.toggle("on", s.id === name));
  if (name === "settings") { loadNetwork(); loadAsnInfo(); }
  if (name === "design" && window.designer) window.designer.render();
  if (name === "history" && window.historyView) window.historyView.load();
  localStorage.setItem("labelprint.tab", name);
}
document.querySelectorAll("#tabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));
$("setupBtn").onclick = () => { showTab("settings"); $("host").focus(); };

// ------------------------------------------------------------------ status & settings
function fillSizes() {
  const opts = cfg.label_sizes.map((s) => `<option value="${s}">${fmtSize(s)}</option>`).join("");
  $("shipSize").innerHTML = opts;
  $("shipSize").value = cfg.ship_size;
  $("shipSizeHint").textContent = `Prints on ${fmtSize(cfg.ship_size)} labels at ${cfg.dpi} dpi (change in Settings).`;
  $("sizes").innerHTML = cfg.label_sizes.map((s) =>
    `<span class="chip">${fmtSize(s)}<button data-size="${s}" title="Remove" aria-label="Remove ${fmtSize(s)}">×</button></span>`).join("");
  if (window.designer) window.designer.sizesChanged();
  document.querySelectorAll("#sizes button").forEach((b) => (b.onclick = () => saveSettings(
    { label_sizes: cfg.label_sizes.filter((s) => s !== b.dataset.size) }, "Label size removed")));
}

function fillSettingsForm() {
  if (document.activeElement !== $("host")) $("host").value = cfg.printer_host;
  $("port").value = cfg.printer_port;
  $("dpi").value = cfg.dpi;
  $("darkness").value = cfg.darkness;
  $("darknessValue").textContent = cfg.darkness > 0 ? "+" + cfg.darkness : cfg.darkness;
  $("speed").value = cfg.speed;
  $("haUrl").value = cfg.ha_url;
  $("haEntity").value = cfg.ha_entity;
  $("haToken").placeholder = cfg.ha_token_set ? "saved – leave empty to keep" : "paste token";
  $("plUrl").value = cfg.paperless_url; $("plPrefix").value = cfg.asn_prefix; $("plDigits").value = cfg.asn_digits; $("plCode").value = cfg.asn_code;
  $("plToken").placeholder = cfg.paperless_token_set ? "saved – leave empty to keep" : "paste token";
}

let settingsVersion = 0; // a status asked for before a save must not bring the old settings back
async function refreshStatus(full = false) {
  let s;
  const version = settingsVersion;
  try { s = await api("/api/status"); } catch (e) { setPill("bad", "Server not reachable"); return; }
  if (version !== settingsVersion) return refreshStatus(full);
  const first = !cfg;
  cfg = s;
  if (first || full) { fillSizes(); fillSettingsForm(); }
  $("footer").textContent = `labelprint ${s.version}`;
  const ha = s.ha_configured;
  const plugOff = ha && s.power === "off";
  const starting = ha && !s.online && Date.now() - poweredOnAt < 90000;
  s.canPowerOn = ha && s.mode === "live" && !s.online && !starting;   // off, or on but not answering
  $("powerBanner").classList.toggle("on", s.canPowerOn);
  $("powerBanner").querySelector("b").textContent = plugOff ? "The printer is switched off." : "The printer is not answering.";
  $("setupBanner").classList.toggle("on", s.mode === "dry-run");
  $("status").disabled = !ha || s.mode === "dry-run";
  $("status").title = !ha ? "" : s.online ? "Turn the printer off" : "Turn the printer on";
  if (s.mode === "dry-run") setPill("warn", "No printer set up");
  else if (plugOff && !s.online) setPill("off", "Printer off");
  else if (starting) setPill("warn", "Starting…");
  else if (!s.online) setPill("bad", "Printer offline");
  else if (s.paper_out) setPill("warn", "Out of paper");
  else if (s.head_up) setPill("warn", "Print head open");
  else if (s.paused) setPill("warn", "Paused");
  else setPill("ok", "Printer ready");
}
function setPill(kind, text) {
  $("status").className = "pill " + kind;
  $("status").lastElementChild.textContent = text;
}

async function saveSettings(changes, msg = "Saved") {
  try {
    const saved = await api("/api/settings", { method: "PUT", json: changes });
    settingsVersion++;
    cfg = { ...cfg, ...saved };
    fillSizes(); fillSettingsForm();
    toast(msg);
    refreshStatus();       // asks the printer, may take a moment
    return true;
  } catch (e) { toast(e.message, "err"); return false; }
}

$("savePrinter").onclick = () => saveSettings({ printer_host: $("host").value.trim(), printer_port: +$("port").value || 9100 }, "Printer saved");
$("testPrinter").onclick = () => busy($("testPrinter"), async () => {
  const r = $("testResult");
  const j = await api("/api/printer/test", { method: "POST", json: { host: $("host").value.trim(), port: +$("port").value || 9100 } });
  r.className = "result " + (j.online ? "ok" : "bad");
  r.textContent = !j.online ? `✗ Not reachable (${j.error || "timeout"})`
    : !j.answered ? "✓ Port open, but no status answer – is this a Zebra/ZPL printer?"
    : j.paper_out ? "✓ Connected – but out of paper" : j.head_up ? "✓ Connected – but the print head is open"
    : j.paused ? "✓ Connected – printer is paused" : "✓ Connected – printer ready. Click Save to use it.";
});
$("scan").onclick = () => busy($("scan"), async () => {
  const j = await api("/api/printer/scan", { method: "POST", json: { cidr: $("cidr").value } });
  $("found").innerHTML = j.hosts.map((h) => `<span class="chip pick" data-host="${esc(h)}">${esc(h)}</span>`).join("")
    || '<span class="hint">Nothing found.</span>';
  document.querySelectorAll("#found .chip").forEach((c) => (c.onclick = () => {
    $("host").value = c.dataset.host; $("port").value = 9100; $("testPrinter").click();
  }));
});
$("testLabel").onclick = async () => (await ensurePrinterReady($("testLabel"), cfg.ship_size)) && busy($("testLabel"), async () => printed(await api("/api/print", {
  method: "POST", json: { title: "Test label", lines: ["labelprint " + (cfg ? cfg.version : ""), new Date().toLocaleString()],
    barcode: "TEST-0001", qr: location.origin, size: cfg && cfg.ship_size } })));
$("resume").onclick = () => busy($("resume"), async () => { await api("/api/printer/resume", { method: "POST", json: {} }); toast("Resumed"); setTimeout(refreshStatus, 1500); });
$("clearQueue").onclick = () => confirm("Drop all jobs waiting in the printer?") &&
  busy($("clearQueue"), async () => { await api("/api/printer/resume", { method: "POST", json: { cancel: true } }); toast("Queue cleared"); setTimeout(refreshStatus, 1500); });

$("addSize").onclick = () => {
  const v = $("newSize").value.trim();
  if (!v) return;
  saveSettings({ label_sizes: [...cfg.label_sizes, v] }, "Label size added").then((ok) => ok && ($("newSize").value = ""));
};
$("darkness").oninput = () => ($("darknessValue").textContent = +$("darkness").value > 0 ? "+" + $("darkness").value : $("darkness").value);
$("saveLabels").onclick = () => saveSettings({ ship_size: $("shipSize").value, dpi: +$("dpi").value, darkness: +$("darkness").value, speed: +$("speed").value });

// ------------------------------------------------------------------ Home Assistant
const haResult = (msg, ok) => { $("haResult").className = "result " + (ok ? "ok" : "bad"); $("haResult").textContent = msg; };
$("saveHa").onclick = async () => {
  if (await saveSettings({ ha_url: $("haUrl").value.trim(), ha_entity: $("haEntity").value.trim(), ha_token: $("haToken").value.trim() }, "Home Assistant saved"))
    $("haToken").value = "";
};
$("testHa").onclick = () => busy($("testHa"), async () => {
  try { const j = await api("/api/ha/test", { method: "POST", json: {} }); haResult(`✓ Connected – ${j.name || j.entity}: ${j.state}`, true); }
  catch (e) { haResult(e.message, false); }
});
let poweredOnAt = 0;
/* Switch the plug; for "on" wait until the printer answers. Resolves true when it is ready. */
async function power(action, btn) {
  let ready = false;
  // the status pill shows the progress itself; other buttons get a spinner
  const run = btn === $("status")
    ? async (fn) => { btn.disabled = true; setPill("warn", action === "on" ? "Starting…" : "Switching off…");
        try { await fn(); } catch (e) { toast(e.message, "err"); } finally { await refreshStatus(); } }
    : (fn) => busy(btn, fn);
  await run(async () => {
    await api("/api/power", { method: "POST", json: { action } });
    if (action === "off") { poweredOnAt = 0; toast("Printer switched off"); await refreshStatus(); return; }
    poweredOnAt = Date.now();
    toast("Printer is starting…");
    await refreshStatus();
    for (let i = 0; i < 30; i++) {
      await new Promise((r) => setTimeout(r, 3000));
      await refreshStatus();
      if (cfg.online) { ready = true; poweredOnAt = 0; toast("Printer is ready ✓"); return; }
    }
    poweredOnAt = 0;
    await refreshStatus();
    toast("The printer did not come online within 90 seconds", "err");
  });
  return ready;
}

/* Before printing: if the printer is off (and Home Assistant can switch it), offer to turn it on first;
   then compare the label length the printer measured with the size about to be printed. */
async function ensurePrinterReady(btn, size) {
  if (!(await ensurePowered(btn))) return false;
  return size ? checkMedia(size) : true;
}

async function checkMedia(size) {
  try { await refreshStatus(); } catch { return true; }
  const m = cfg && cfg.online ? cfg.media_length_dots : null;  // label + gap, measured by the printer
  if (!m) return true;
  const dots = (mm) => Math.round(mm / 25.4 * cfg.dpi);
  const h = dots(+size.split("x")[1]);
  if (m >= h - dots(2) && m <= h + dots(8)) return true;
  const loaded = cfg.label_sizes.find((s) => { const x = dots(+s.split("x")[1]); return m >= x - dots(2) && m <= x + dots(8); });
  const what = loaded ? `the ${fmtSize(loaded)} roll` : `labels of about ${Math.round(m / cfg.dpi * 25.4)} mm (incl. gap)`;
  return confirm(`The printer reports ${what}, but this label is ${fmtSize(size)}.\n\n` +
    "Print anyway? (If you just changed the roll, run Calibrate in Settings › Printer configuration first.)");
}

async function ensurePowered(btn) {
  if (cfg && cfg.online === undefined) await refreshStatus();   // just opened: the printer has not answered yet
  if (!cfg || !cfg.ha_configured || cfg.mode !== "live" || cfg.online) return true;
  if (Date.now() - poweredOnAt < 90000) { toast("The printer is still starting – try again in a moment", "err"); return false; }
  if (!confirm(cfg.power === "off" ? "The printer is switched off. Turn it on and print when it is ready?"
    : "The printer is not answering. Switch its plug on and print when it is ready?")) return false;
  return power("on", btn);
}
$("status").onclick = () => {
  if (!cfg || !cfg.ha_configured) return;
  if (cfg.online) { if (confirm("Turn the printer off?")) power("off", $("status")); }
  else power("on", $("status"));
};
$("powerBtn").onclick = () => power("on", $("powerBtn"));
$("haOn").onclick = () => power("on", $("haOn"));
$("haOff").onclick = () => confirm("Switch the plug off? Jobs still in the printer are lost.") && power("off", $("haOff"));

// ------------------------------------------------------------------ Paperless (ASN labels)
const plResult = (msg, ok) => { $("plResult").className = "result " + (ok ? "ok" : "bad"); $("plResult").textContent = msg; };
$("savePl").onclick = async () => {
  if (await saveSettings({ paperless_url: $("plUrl").value.trim(), paperless_token: $("plToken").value.trim(), asn_prefix: $("plPrefix").value.trim(),
    asn_digits: +$("plDigits").value || 5, asn_code: $("plCode").value }, "Paperless saved")) $("plToken").value = "";
};
const asnInfo = (n) => {
  $("asnNext").placeholder = n.number;
  $("asnInfo").textContent = `Next: ${n.text}` + (n.source === "paperless" ? ` (Paperless: ${n.paperless_next}, last printed here: ${n.last_printed || "–"})` : ` · last printed: ${n.last_printed || "–"}`);
};
async function loadAsnInfo() { try { asnInfo(await api("/api/asn/next")); } catch (e) { $("asnInfo").textContent = e.message; } }
$("testPl").onclick = () => busy($("testPl"), async () => {
  try {
    const n = await api("/api/asn/next"); asnInfo(n);
    plResult(n.source === "paperless" ? `✓ Connected – next ASN: ${n.text}` : "No Paperless URL/token saved – numbers are counted here only.", n.source === "paperless");
  } catch (e) { plResult(e.message, false); }
});
$("setAsnNext").onclick = () => busy($("setAsnNext"), async () => {
  const n = parseInt($("asnNext").value, 10);
  if (!(n > 0)) return toast("Enter the next number (1 or higher)", "err");
  try { const r = await api("/api/asn/next", { method: "POST", json: { number: n } }); asnInfo(r); $("asnNext").value = ""; toast(`Next ASN: ${r.text}`); }
  catch (e) { toast(e.message, "err"); }
});

$("resetAsn").onclick = () => confirm("Forget the ASNs printed here (e.g. test prints)? Without Paperless the next number is 1 again.") &&
  busy($("resetAsn"), async () => {
    try { const r = await api("/api/asn/reset", { method: "POST", json: {} }); asnInfo(r); plResult(`✓ Counter reset – next ASN: ${r.text}`, true); }
    catch (e) { plResult(e.message, false); }
  });

// ------------------------------------------------------------------ printer configuration & network
$("applyConfig").onclick = () => {
  const d = { media: $("cfgMedia").value, method: $("cfgMethod").value, mode: $("cfgMode").value, save: true };
  if (!d.media && !d.method && !d.mode) return toast("Nothing selected", "err");
  if (confirm("Save these settings in the printer?"))
    busy($("applyConfig"), async () => { await api("/api/printer/config", { method: "POST", json: d }); toast("Saved in the printer"); });
};
$("calibrate").onclick = () => confirm("Calibrate now? The printer feeds a few labels.") &&
  busy($("calibrate"), async () => { await api("/api/printer/calibrate", { method: "POST", json: {} }); toast("Calibrating…"); });
$("configLabel").onclick = () => busy($("configLabel"), async () => { await api("/api/printer/config-label", { method: "POST", json: {} }); toast("Printing configuration label"); });

let netLoaded = false;
async function loadNetwork() {
  if (netLoaded || !$("networkCard").open || !cfg || cfg.mode === "dry-run") return;
  if (!cfg.online) { $("netInfo").className = "result bad"; $("netInfo").textContent = "Turn the printer on to read its network settings."; return; }
  try {
    const n = await api("/api/printer/network");
    netLoaded = true;
    $("netInfo").className = "result";
    $("netInfo").textContent = `Current: ${n.ip} · mask ${n.netmask} · gateway ${n.gateway} · ${n.protocol} · MAC ${n.mac}`;
    $("netIp").value = n.ip; $("netMask").value = n.netmask; $("netGw").value = n.gateway;
    $("netProto").value = n.protocol === "dhcp" ? "dhcp" : "static";
    $("netStatic").hidden = $("netProto").value !== "static";
  } catch (e) {
    $("netInfo").className = "result bad";
    $("netInfo").textContent = cfg && !cfg.online ? "Turn the printer on to read its network settings." : "Could not read: " + e.message;
  }
}
$("networkCard").addEventListener("toggle", loadNetwork);
$("netProto").onchange = () => ($("netStatic").hidden = $("netProto").value !== "static");
$("applyNet").onclick = () => {
  const d = { protocol: $("netProto").value, ip: $("netIp").value.trim(), netmask: $("netMask").value.trim(), gateway: $("netGw").value.trim() };
  const msg = d.protocol === "static"
    ? `Switch the printer to ${d.ip} (mask ${d.netmask}, gateway ${d.gateway}) and restart it?\n\nWrong values make it unreachable on the network.`
    : "Switch the printer to DHCP and restart it? You will have to find its new address yourself.";
  if (!confirm(msg)) return;
  busy($("applyNet"), async () => {
    await api("/api/printer/network", { method: "POST", json: d });
    toast("Printer restarts – wait about 30 seconds");
    netLoaded = false;
    setTimeout(() => { refreshStatus(true); loadNetwork(); }, 35000);
  });
};

// ------------------------------------------------------------------ profiles
async function loadProfiles(select) {
  profiles = await api("/api/profiles");
  const names = Object.keys(profiles).sort((a, b) => a.localeCompare(b));
  $("profile").innerHTML = '<option value="">Automatic</option>' + names.map((n) => `<option>${esc(n)}</option>`).join("");
  if (select !== undefined && profiles[select]) $("profile").value = select;
  $("profiles").innerHTML = names.map((n) =>
    `<span class="chip">${esc(n)} <small>${profiles[n].keywords.map(esc).join(", ") || "no keywords"}</small>` +
    `<button data-name="${esc(n)}" title="Delete" aria-label="Delete ${esc(n)}">×</button></span>`).join("") || '<span class="hint">No profiles yet.</span>';
  document.querySelectorAll("#profiles button").forEach((b) => (b.onclick = async () => {
    if (!confirm(`Delete profile "${b.dataset.name}"?`)) return;
    try { await api("/api/profiles/" + encodeURIComponent(b.dataset.name), { method: "DELETE" }); toast("Profile deleted"); loadProfiles(); }
    catch (e) { toast(e.message, "err"); }
  }));
}
function profileForm() {
  const name = $("profile").value;
  const p = profiles[name];
  $("profileName").value = p ? name : "";
  $("profileKeywords").value = p ? p.keywords.join(", ") : "";
  $("profileTitle").textContent = p ? `Update profile "${name}"` : "Save as profile";
  $("saveProfile").textContent = p ? "Update profile" : "Save profile";
}
$("profile").onchange = () => {
  const p = profiles[$("profile").value];
  if (p) { crop = p.crop; $("rotate").value = p.rotate; $("pageSel").value = Math.min(p.page || 0, upload.pages - 1); loadPage(); }
  else crop = null;
  drawBox(); profileForm(); preview();
};
$("saveProfile").onclick = async () => {
  const name = $("profileName").value.trim();
  const current = $("profile").value;
  if (!name) return toast("Enter a name for the profile", "err");
  if (!crop) return toast("Drag a rectangle around the label first", "err");
  try {
    await api("/api/profiles/" + encodeURIComponent(name), { method: "PUT", json: {
      crop, rotate: +$("rotate").value, page: +$("pageSel").value, rename_from: current || undefined,
      keywords: $("profileKeywords").value.split(",") } });
    toast(current ? "Profile updated" : "Profile saved");
    await loadProfiles(name); profileForm();
    $("detect").className = "ok"; $("detect").textContent = `✓ Profile: ${name}`;
  } catch (e) { toast(e.message, "err"); }
};
$("exportProfiles").onclick = async () => {
  try {
    const r = await api("/api/profiles.json", { raw: true });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(await r.blob()), download: "labelprint-profiles.json" });
    a.click(); URL.revokeObjectURL(a.href);
  } catch (e) { toast(e.message, "err"); }
};
$("importProfiles").onclick = () => $("importFile").click();
$("importFile").onchange = async (e) => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  try {
    const j = await api("/api/profiles/import", { method: "POST", json: JSON.parse(await f.text()) });
    toast(`${j.imported} profile(s) imported`); loadProfiles();
  } catch (err) { toast("Import failed: " + err.message, "err"); }
};

// ------------------------------------------------------------------ shipping label: upload, crop, preview
const drop = $("drop");
drop.onclick = () => $("file").click();
drop.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("file").click(); } };
$("file").onchange = (e) => { if (e.target.files[0]) uploadFile(e.target.files[0]); e.target.value = ""; };
let dragDepth = 0;
addEventListener("dragenter", (e) => { e.preventDefault(); dragDepth++; document.body.classList.add("dragging"); });
addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; document.body.classList.remove("dragging"); } });
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => {
  e.preventDefault(); dragDepth = 0; document.body.classList.remove("dragging");
  const f = e.dataTransfer.files[0];
  if (f) { showTab("ship"); uploadFile(f); }
});
addEventListener("paste", (e) => {
  const f = [...(e.clipboardData?.files || [])][0];
  if (f) { showTab("ship"); uploadFile(f); }
});

/* Show an upload in the editor, with its recognised profile applied. */
async function openUpload(j, name) {
  upload = { ...j, name: name || "" }; crop = null;
  $("pageText").hidden = true;
  $("rotate").value = 0;
  $("pageSel").innerHTML = Array.from({ length: j.pages }, (_, i) => `<option value="${i}">${i + 1} / ${j.pages}</option>`).join("");
  await loadProfiles(j.detected || "");
  const p = profiles[j.detected];
  if (p) { crop = p.crop; $("rotate").value = p.rotate; $("pageSel").value = Math.min(p.page || 0, j.pages - 1); }
  $("detect").className = p ? "ok" : "no";
  $("detect").textContent = p ? `✓ Recognised: ${j.detected}` : "No profile recognised – the label is cropped automatically, or drag a rectangle.";
  profileForm();
  $("work").classList.add("on");
  loadPage(); preview();
}

async function uploadFile(f) {
  const label = drop.firstChild;
  label.textContent = "Uploading…";
  try {
    const j = await api("/api/upload", { method: "POST", body: f });
    await openUpload(j, f.name);
    setTimeout(() => $("work").scrollIntoView({ behavior: "smooth", block: "start" }), 60);
  } catch (e) { toast(e.message, "err"); }
  label.textContent = "Choose a PDF or image";
}
/* Open a shipping label restored from the history: preset its crop so it can be saved as a profile. */
async function openRestoredUpload(r) {
  upload = { id: r.id, pages: r.pages, name: r.title };
  const p = r.render || {};
  crop = p.crop || null;
  $("rotate").value = p.rotate || 0;
  $("pageSel").innerHTML = Array.from({ length: r.pages }, (_, i) => `<option value="${i}">${i + 1} / ${r.pages}</option>`).join("");
  $("pageSel").value = Math.min(p.page || 0, r.pages - 1);
  await loadProfiles(p.profile && profiles[p.profile] ? p.profile : "");
  if (!(p.profile && profiles[p.profile])) $("profile").value = "";
  profileForm();
  $("detect").className = "ok";
  $("detect").textContent = `↺ From the history: ${r.title}`;
  $("pageText").hidden = !r.text;
  $("pageText").textContent = r.text ? `Text on the page (for keywords): ${r.text}` : "";
  showTab("ship");
  $("work").classList.add("on");
  loadPage(); preview();
  setTimeout(() => (p.profile ? $("work") : $("profileName")).scrollIntoView({ behavior: "smooth", block: "center" }), 80);
}

function loadPage() { $("page").onload = drawBox; $("page").src = `/api/page/${upload.id}?page=${$("pageSel").value}`; }
$("pageSel").onchange = () => { loadPage(); preview(); };
$("rotate").onchange = preview;

function drawBox() {
  const b = $("box"), im = $("page");
  if (!crop) { b.style.display = "none"; return; }
  Object.assign(b.style, {
    display: "block", left: crop[0] * im.clientWidth + "px", top: crop[1] * im.clientHeight + "px",
    width: (crop[2] - crop[0]) * im.clientWidth + "px", height: (crop[3] - crop[1]) * im.clientHeight + "px",
  });
}
addEventListener("resize", drawBox);
let dragStart = null;
const stage = $("stage");
const pos = (e) => {
  const r = $("page").getBoundingClientRect();
  return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))];
};
stage.onpointerdown = (e) => { dragStart = pos(e); stage.setPointerCapture(e.pointerId); };
stage.onpointermove = (e) => {
  if (!dragStart) return;
  const p = pos(e);
  crop = [Math.min(dragStart[0], p[0]), Math.min(dragStart[1], p[1]), Math.max(dragStart[0], p[0]), Math.max(dragStart[1], p[1])];
  drawBox();
};
stage.onpointerup = () => {
  if (!dragStart) return;
  dragStart = null;
  if (crop && (crop[2] - crop[0] < 0.03 || crop[3] - crop[1] < 0.03)) { crop = null; drawBox(); return; }
  if ($("profile").value) { $("profile").value = ""; } // a manual crop leaves the profile; the form keeps its name for "update"
  preview();
};

function renderParams() {
  const q = new URLSearchParams({ rotate: $("rotate").value, page: $("pageSel").value });
  if ($("profile").value) q.set("profile", $("profile").value);
  else if (crop) q.set("crop", crop.map((v) => v.toFixed(4)).join(","));
  return q;
}
let previewTimer;
const previewBusy = (on) => $("preview").parentElement.classList.toggle("loading", on);
$("preview").onload = () => previewBusy(false);
function preview() {
  if (!upload) return;
  clearTimeout(previewTimer);
  previewBusy(true);
  previewTimer = setTimeout(() => ($("preview").src = `/api/render/${upload.id}?${renderParams()}&t=${Date.now()}`), 120);
}
$("preview").onerror = () => { previewBusy(false); if (upload) toast("Preview failed – please upload the file again", "err"); };
$("printShip").onclick = async () => upload && (await ensurePrinterReady($("printShip"), cfg.ship_size)) && busy($("printShip"), async () => {
  const d = Object.fromEntries(renderParams());
  printed(await api("/api/print-file", { method: "POST", json: { ...d, id: upload.id, name: upload.name, copies: +$("shipCopies").value || 1 } }));
});

// Ctrl/⌘+P on the shipping tab prints the label instead of the web page
addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "p" && $("ship").classList.contains("on") && upload) {
    e.preventDefault();
    const n = +$("shipCopies").value || 1;
    if (confirm(`Print ${n} shipping label${n > 1 ? "s" : ""} (${fmtSize(cfg.ship_size)})?`)) $("printShip").click();
  }
});

// ------------------------------------------------------------------ install as app (Chrome/Edge/Android)
let installEvent = null;
addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvent = e; $("installBtn").hidden = false; });
$("installBtn").onclick = async () => { if (!installEvent) return; installEvent.prompt(); await installEvent.userChoice; installEvent = null; $("installBtn").hidden = true; };

// ------------------------------------------------------------------ uploads opened by link (iOS shortcut)
/* An iOS shortcut uploads the file itself (POST /api/upload) and then opens https://host/#upload=<id>&name=<file name>.
   The page opens that upload in the shipping tab with the preview. */
async function openUploadFromLink() {
  if (!location.hash.startsWith("#upload=")) return false;
  const params = new URLSearchParams(location.hash.slice(1));
  history.replaceState(null, "", location.pathname + location.search);   // not again on reload
  const id = (params.get("upload") || "").trim();
  if (!id) { toast("The shortcut opened labelprint without an upload id – check its last steps", "err"); return true; }
  if (id.startsWith("error:")) { toast("Upload from the shortcut failed: " + id.slice(6), "err"); return true; }
  try {
    const j = await api("/api/upload/" + encodeURIComponent(id));
    showTab("ship");
    await openUpload(j, params.get("name"));
  } catch (e) { toast(e.message, "err"); }
  return true;
}
addEventListener("hashchange", openUploadFromLink);

// ------------------------------------------------------------------ start
async function start() {
  // settings come at once; the printer is asked in the background (it takes seconds to time out while it is off)
  try { cfg = await api("/api/settings"); fillSizes(); fillSettingsForm(); } catch { /* refreshStatus shows the problem */ }
  refreshStatus();
  if (await openUploadFromLink()) return;
  const t = localStorage.getItem("labelprint.tab"); if (t && $(t)) showTab(t);
  loadProfiles().catch((e) => toast(e.message, "err"));
}
start();
setInterval(() => document.hidden || refreshStatus(), 20000);
document.addEventListener("visibilitychange", () => document.hidden || refreshStatus());

// share-shortcut card: show this instance's own address
{ const s = document.getElementById("scServer"); if (s) s.textContent = location.origin; }
