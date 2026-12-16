"use strict";
/* History tab: recently printed labels with reprint, open again and "save as profile". */
(function () {
  const ago = (t) => {
    const s = Math.round(Date.now() / 1000 - t);
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return new Date(t * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  };

  async function load() {
    let list;
    try { list = await api("/api/history"); } catch (e) { $("historyList").innerHTML = `<p class="result bad">${esc(e.message)}</p>`; return; }
    $("clearHistory").hidden = !list.length;
    $("historyList").innerHTML = list.map((e) => `
      <div class="card hist" data-id="${e.id}" data-size="${e.size}">
        <div class="histThumb"><img src="/api/history/${e.id}/thumb" alt="" loading="lazy"></div>
        <div class="histBody">
          <div class="histTitle">${esc(e.title)}</div>
          <div class="hint" style="margin:0">${e.kind === "ship" ? "Shipping label" : "Designer"} · ${fmtSize(e.size)} · ${e.copies}× · ${ago(e.time)}${e.result === "dry-run" ? " · not printed (no printer)" : ""}</div>
          <div class="histActions">
            <button type="button" data-act="reprint">Reprint</button>
            ${e.can_restore ? `<button type="button" class="alt" data-act="restore">${e.kind === "ship" ? "Edit / save as profile" : "Open in designer"}</button>` : ""}
          </div>
          <button type="button" class="histDel" data-act="delete" title="Remove from history" aria-label="Remove from history">×</button>
        </div>
      </div>`).join("") || '<div class="card"><p class="hint" style="margin:0">Nothing printed yet. Printed shipping and designer labels show up here.</p></div>';
    $("historyList").querySelectorAll("button[data-act]").forEach((b) => (b.onclick = () => act(b.closest(".hist").dataset.id, b.dataset.act, b)));
  }

  async function act(id, what, btn) {
    if (what === "reprint") {
      if (!(await ensurePrinterReady(btn, btn.closest(".hist").dataset.size))) return;
      return busy(btn, async () => printed(await api(`/api/history/${id}/reprint`, { method: "POST", json: { copies: 1 } })));
    }
    if (what === "restore") {
      return busy(btn, async () => {
        const r = await api(`/api/history/${id}/restore`, { method: "POST", json: {} });
        if (r.kind === "design") { window.designer.load(r.design); showTab("design"); toast(`Opened "${r.title}" in the designer`); }
        else await openRestoredUpload(r);
      });
    }
    if (what === "delete") {
      try { await api(`/api/history/${id}`, { method: "DELETE" }); load(); } catch (e) { toast(e.message, "err"); }
    }
  }

  $("clearHistory").onclick = async () => {
    if (!confirm("Delete the whole print history? Stored shipping labels (with addresses) are removed from the server.")) return;
    try { await api("/api/history", { method: "DELETE" }); toast("History cleared"); load(); } catch (e) { toast(e.message, "err"); }
  };

  window.historyView = { load };
})();
