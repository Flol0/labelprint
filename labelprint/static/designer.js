"use strict";
/* Label designer. Templates produce a list of elements; "Customize layout" turns that list into freely
   movable elements. Everything is rendered in the browser at the printer's exact resolution, and the
   1-bit canvas shown as preview is exactly what is sent to the printer (POST /api/print-image). */
(function () {
  const FONT = "Inter, -apple-system, 'Segoe UI', sans-serif";
  qrcode.stringToBytes = qrcode.stringToBytesFuncs["UTF-8"];

  const TEMPLATES = {
    "icon-title": { name: "Icon + text", icon: "tag", fields: ["icon", "title", "subtitle"] },
    "title-qr": { name: "Text + QR", icon: "qr-code", fields: ["title", "subtitle", "qr"] },
    "wifi": { name: "Wi-Fi", icon: "wifi", fields: ["title", "wifi"] },
    "barcode": { name: "Barcode", icon: "barcode", fields: ["title", "barcode"] },
    "big-icon": { name: "Big icon", icon: "star", fields: ["icon", "title"] },
    "text": { name: "Text", icon: "file-text", fields: ["title", "text"] },
    "sign": { name: "Sign", icon: "triangle-alert", fields: ["icon", "title", "text"] },
    "asn": { name: "ASN label", icon: "archive", fields: ["asnStart", "subtitle"] },
  };
  const ELEMENT_TYPES = {
    text: { name: "Text", icon: "file-text" }, icon: { name: "Icon", icon: "star" }, qr: { name: "QR", icon: "qr-code" },
    wifi: { name: "Wi-Fi QR", icon: "wifi" }, barcode: { name: "Barcode", icon: "barcode" }, box: { name: "Frame", icon: "box" },
  };
  const DEFAULT = {
    template: "icon-title", mode: "template", elements: [], size: "", align: "left", border: false, invert: false, heavy: true,
    icon: "package", title: "Label", subtitle: "", text: "", qr: "", barcode: "",
    ssid: "", pass: "", sec: "WPA", hidden: false, showPass: true, titlePt: 0, textPt: 0,
  };
  const ptLabel = (pt) => (pt > 0 ? `${Math.max(6, pt)} pt` : "Auto");

  let state = { ...DEFAULT, ...JSON.parse(localStorage.getItem("labelprint.design") || "{}") };
  let icons = {};
  let designs = {};
  let selected = -1;
  let openName = localStorage.getItem("labelprint.designName") || "";   // the saved design being edited
  const canvas = $("designCanvas");

  // ---------------------------------------------------------------- data
  const iconsReady = fetch("icons.json").then((r) => r.json()).then((d) => (icons = d.icons)).catch(() => {});
  const fontsReady = Promise.all(["400", "700", "900"].map((w) => document.fonts.load(`${w} 40px Inter`))).catch(() => {});

  const today = () => new Date().toLocaleDateString(undefined, { year: "numeric", month: "2-digit", day: "2-digit" });
  let currentAsn = null;                                         // {number, text, ...} from /api/asn/next
  const shownAsn = () => {
    const manual = parseInt(($("dAsnStart") || {}).value, 10);
    return manual > 0 && cfg ? asnText(manual) : currentAsn ? currentAsn.text : "ASN-----";
  };
  const fill = (s) => String(s || "").replace(/\{date\}/gi, today()).replace(/\{asn\}/gi, shownAsn());
  const usesAsn = () => JSON.stringify(state.mode === "free" ? state.elements : { t: state.template }).includes(state.mode === "free" ? "{asn}" : '"asn"');
  const asnText = (n) => `${cfg.asn_prefix}${String(n).padStart(cfg.asn_digits, "0")}`;
  async function fetchAsn() {
    try { currentAsn = await api("/api/asn/next"); } catch (e) { currentAsn = null; $("designError").textContent = e.message; }
    return currentAsn;
  }
  const wifiEscape = (s) => String(s || "").replace(/([\\;,:"])/g, "\\$1");
  const wifiPayload = (w) => w && w.ssid
    ? `WIFI:T:${w.sec === "nopass" ? "nopass" : w.sec || "WPA"};S:${wifiEscape(w.ssid)};` +
      (w.sec === "nopass" ? "" : `P:${wifiEscape(w.pass)};`) + (w.hidden ? "H:true;" : "") + ";"
    : "";
  const wifiOf = (s) => ({ ssid: s.ssid, pass: s.pass, sec: s.sec, hidden: s.hidden });

  function sizeDots() {
    const size = state.size && cfg && cfg.label_sizes.includes(state.size) ? state.size : (cfg ? cfg.label_sizes[0] : "100x150");
    const [w, h] = size.split("x").map(Number);
    const dpi = cfg ? cfg.dpi : 203;
    return { size, w: Math.round(w / 25.4 * dpi), h: Math.round(h / 25.4 * dpi), mmW: w, mmH: h, dpi };
  }

  // ---------------------------------------------------------------- drawing primitives
  function wrap(ctx, text, maxW) {
    const out = [];
    out.broken = false;                                          // true if a word had to be split
    for (const para of text.split("\n")) {
      let line = "";
      for (const word of para.split(/\s+/).filter(Boolean)) {
        const test = line ? line + " " + word : word;
        if (ctx.measureText(test).width <= maxW || !line) {
          if (!line && ctx.measureText(word).width > maxW) {        // a single word too long: break it
            out.broken = true;
            let part = "";
            for (const ch of word) {
              if (ctx.measureText(part + ch).width > maxW && part) { out.push(part); part = ch; } else part += ch;
            }
            line = part;
          } else line = test;
        } else { out.push(line); line = word; }
      }
      out.push(line);
    }
    return out;
  }

  /* Draw text in a box: with pt > 0 at that fixed size (wrapped to the box width), otherwise at the
     largest size that fits the box. */
  function fitText(ctx, text, box, { weight = 400, align = "left", valign = "middle", lh = 1.12, pt = 0, dpi = 203 } = {}) {
    text = fill(text).trim();
    if (!text || box.w < 4 || box.h < 4) return;
    let lo = 6, hi = box.h, best = 6, bestLines = [text];
    if (pt > 0) {
      best = Math.max(6, pt) / 72 * dpi;
      ctx.font = `${weight} ${best}px ${FONT}`;
      bestLines = wrap(ctx, text, box.w);
      lo = hi;                                                   // skip the search
    }
    // largest size that fits without splitting a word; only if none exists, allow split words
    for (const allowBreak of [false, true]) {
      let l = lo, hh = hi, found = false;
      while (hh - l > 0.5) {
        const mid = (l + hh) / 2;
        ctx.font = `${weight} ${mid}px ${FONT}`;
        const lines = wrap(ctx, text, box.w);
        if ((allowBreak || !lines.broken) && lines.length * mid * lh <= box.h && lines.every((x) => ctx.measureText(x).width <= box.w)) {
          best = mid; bestLines = lines; l = mid; found = true;
        } else hh = mid;
      }
      if (found || pt > 0) break;
    }
    ctx.font = `${weight} ${best}px ${FONT}`;
    ctx.textBaseline = "middle";
    ctx.textAlign = align;
    const block = bestLines.length * best * lh;
    let y = valign === "top" ? box.y : valign === "bottom" ? box.y + box.h - block : box.y + (box.h - block) / 2;
    const x = align === "center" ? box.x + box.w / 2 : align === "right" ? box.x + box.w : box.x;
    for (const l of bestLines) { ctx.fillText(l, x, y + best * lh / 2); y += best * lh; }
  }

  const imgCache = new Map();
  function iconImage(name, px, color) {
    const sw = Math.min(3, Math.max(2, 3.2 / (px / 24)));       // keep strokes >= ~3 dots so they survive 1-bit
    const key = `${name}|${px}|${color}|${sw.toFixed(2)}`;
    if (!imgCache.has(key)) {
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${px}" height="${px}" fill="none" ` +
        `stroke="${color}" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round">${icons[name].svg}</svg>`;
      imgCache.set(key, new Promise((resolve, reject) => {
        const img = new Image();
        img.onload = () => resolve(img);
        img.onerror = reject;
        img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
      }));
    }
    return imgCache.get(key);
  }

  function drawQr(ctx, data, box, fg) {
    if (!data) return;
    const q = qrcode(0, "M");
    q.addData(data);
    q.make();
    const n = q.getModuleCount();
    const mod = Math.floor(Math.min(box.w, box.h) / (n + 2));    // one module of quiet zone inside the box
    if (mod < 2) throw new Error("The QR content is too long for this size – make the QR bigger or the text shorter");
    const x0 = Math.round(box.x + (box.w - n * mod) / 2), y0 = Math.round(box.y + (box.h - n * mod) / 2);
    ctx.fillStyle = fg;
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (q.isDark(r, c)) ctx.fillRect(x0 + c * mod, y0 + r * mod, mod, mod);
  }

  function drawBarcode(ctx, value, box, fg, bg) {
    value = fill(value);
    if (!value) return;
    const probe = document.createElement("canvas");
    JsBarcode(probe, value, { format: "CODE128", width: 1, height: 10, margin: 0, displayValue: false });
    const textH = Math.round(Math.min(box.h * 0.22, box.w * 0.08));
    const mod = Math.floor(box.w / probe.width);
    if (mod < 1) throw new Error("The barcode is too long for this size – make it wider or the content shorter");
    const bars = document.createElement("canvas");
    JsBarcode(bars, value, { format: "CODE128", width: mod, height: Math.max(10, Math.round(box.h - textH - 4)), margin: 0,
      displayValue: false, lineColor: fg, background: bg });
    ctx.drawImage(bars, Math.round(box.x + (box.w - bars.width) / 2), Math.round(box.y));
    ctx.fillStyle = fg;
    fitText(ctx, value, { x: box.x, y: box.y + box.h - textH, w: box.w, h: textH }, { align: "center" });
  }

  /* Draw one element; box in dots. */
  async function drawElement(ctx, el, box, fg, bg, dpi) {
    ctx.fillStyle = fg;
    if (el.type === "text") fitText(ctx, el.text, box, { weight: el.weight || 400, align: el.align || "left", valign: el.valign || "middle", pt: el.pt || 0, dpi });
    else if (el.type === "icon") {
      if (!el.name || !icons[el.name]) return;
      const px = Math.floor(Math.min(box.w, box.h));
      if (px < 8) return;
      ctx.drawImage(await iconImage(el.name, px, fg), Math.round(box.x + (box.w - px) / 2), Math.round(box.y + (box.h - px) / 2), px, px);
    } else if (el.type === "qr") drawQr(ctx, fill(el.data), box, fg);
    else if (el.type === "wifi") drawQr(ctx, wifiPayload(el.wifi), box, fg);
    else if (el.type === "barcode") drawBarcode(ctx, el.data, box, fg, bg);
    else if (el.type === "box") {
      const t = Math.max(2, Math.round((el.line || 0.6) / 25.4 * dpi));
      const r = Math.round((el.radius || 0) / 25.4 * dpi);
      ctx.beginPath();
      ctx.roundRect(box.x + t / 2, box.y + t / 2, Math.max(1, box.w - t), Math.max(1, box.h - t), Math.min(r, box.w / 2, box.h / 2));
      if (el.filled) { ctx.fill(); } else { ctx.lineWidth = t; ctx.strokeStyle = fg; ctx.stroke(); }
    }
  }

  // ---------------------------------------------------------------- templates -> elements (boxes in dots)
  const split = (b, frac, vertical, gap) => vertical
    ? [{ x: b.x, y: b.y, w: b.w, h: b.h * frac - gap / 2 }, { x: b.x, y: b.y + b.h * frac + gap / 2, w: b.w, h: b.h * (1 - frac) - gap / 2 }]
    : [{ x: b.x, y: b.y, w: b.w * frac - gap / 2, h: b.h }, { x: b.x + b.w * frac + gap / 2, y: b.y, w: b.w * (1 - frac) - gap / 2, h: b.h }];

  function templateElements(s, W, H, dpi) {
    const out = [];
    const add = (type, box, props) => out.push({ type, ...box, ...props });
    const m = Math.round(Math.min(W, H) * 0.07);
    let box = { x: m, y: m, w: W - 2 * m, h: H - 2 * m };
    const landscape = W >= H * 1.15;
    const gap = Math.round(Math.min(W, H) * 0.05);
    const titleW = s.heavy ? 900 : 700;
    if (s.border || s.template === "sign") {
      const t = Math.max(3, Math.round(Math.min(W, H) * (s.template === "sign" ? 0.035 : 0.02)));
      const half = Math.round(m * 0.35);
      add("box", { x: half, y: half, w: W - 2 * half, h: H - 2 * half },
        { line: t / dpi * 25.4, radius: Math.min(W, H) * 0.05 / dpi * 25.4 });
      const d = Math.round(t * 1.2);
      box = { x: box.x + d, y: box.y + d, w: box.w - 2 * d, h: box.h - 2 * d };
    }
    const textBlock = (b, title, second, align) => {
      if (title && second) {
        const [a, c] = split(b, 0.6, true, b.h * 0.04);
        add("text", a, { text: title, weight: titleW, align, valign: "bottom", pt: s.titlePt || 0 });
        add("text", c, { text: second, weight: 400, align, valign: "top", pt: s.textPt || 0 });
      } else if (title || second) add("text", b, { text: title || second, weight: title ? titleW : 400, align, valign: "middle",
        pt: (title ? s.titlePt : s.textPt) || 0 });
    };
    const t = s.template;
    if (t === "icon-title" || t === "sign") {
      const second = t === "sign" ? s.text : s.subtitle;
      if (!s.icon) textBlock(box, s.title, second, s.align);
      else if (landscape) {
        const [a, b] = split(box, Math.min(box.h, box.w * 0.4) / box.w, false, gap);
        add("icon", a, { name: s.icon });
        textBlock(b, s.title, second, s.align);
      } else {
        const [a, b] = split(box, t === "sign" ? 0.45 : 0.5, true, gap);
        add("icon", a, { name: s.icon });
        textBlock(b, s.title, second, "center");
      }
    } else if (t === "title-qr" || t === "wifi") {
      const code = t === "wifi" ? { type: "wifi", props: { wifi: wifiOf(s) } } : { type: "qr", props: { data: s.qr } };
      const hasCode = t === "wifi" ? !!s.ssid : !!s.qr;
      let second = s.subtitle;
      if (t === "wifi") second = [s.ssid && `Network: ${s.ssid}`, s.showPass && s.pass && s.sec !== "nopass" && `Password: ${s.pass}`].filter(Boolean).join("\n");
      const title = t === "wifi" ? (s.title || "Wi-Fi") : s.title;
      if (!hasCode) textBlock(box, title, second, s.align);
      else if (landscape) {
        const q = Math.min(box.h, box.w * 0.5);
        const [a, b] = split(box, 1 - q / box.w, false, gap);
        textBlock(a, title, second, s.align);
        add(code.type, b, code.props);
      } else {
        const [a, b] = split(box, 0.32, true, gap);
        textBlock(a, title, second, "center");
        add(code.type, b, code.props);
      }
    } else if (t === "barcode") {
      if (!s.barcode) textBlock(box, s.title, "", s.align);
      else {
        const [a, b] = s.title ? split(box, landscape ? 0.34 : 0.3, true, gap) : [null, box];
        if (a) add("text", a, { text: s.title, weight: titleW, align: s.align, pt: s.titlePt || 0 });
        add("barcode", b, { data: s.barcode });
      }
    } else if (t === "big-icon") {
      if (s.title) {
        const [a, b] = split(box, 0.74, true, gap * 0.6);
        add("icon", a, { name: s.icon });
        add("text", b, { text: s.title, weight: titleW, align: "center", pt: s.titlePt || 0 });
      } else add("icon", box, { name: s.icon });
    } else if (t === "text") textBlock(box, s.title, s.text, s.align);
    else if (t === "asn") {
      const qr = !cfg || cfg.asn_code !== "code128";
      if (qr) {
        const [a, b] = landscape ? split(box, Math.min(box.h, box.w * 0.45) / box.w, false, gap) : split(box, 0.62, true, gap);
        add("qr", a, { data: "{asn}" });
        if (s.subtitle) {
          const [c1, c2] = split(b, 0.62, true, b.h * 0.05);
          add("text", c1, { text: "{asn}", weight: 900, align: landscape ? "left" : "center", valign: "bottom", pt: s.titlePt || 0 });
          add("text", c2, { text: s.subtitle, weight: 400, align: landscape ? "left" : "center", valign: "top", pt: s.textPt || 0 });
        } else add("text", b, { text: "{asn}", weight: 900, align: landscape ? "left" : "center", pt: s.titlePt || 0 });
      } else {
        const [a, b] = s.subtitle ? split(box, 0.22, true, gap * 0.5) : [null, box];
        if (a) add("text", a, { text: s.subtitle, weight: 700, align: "center", pt: s.textPt || 0 });
        add("barcode", b, { data: "{asn}" });
      }
    }
    return out;
  }

  // free elements are stored as fractions of the label, so they follow a size change
  const toFrac = (el, W, H) => ({ ...el, x: el.x / W, y: el.y / H, w: el.w / W, h: el.h / H });
  const toDots = (el, W, H) => ({ x: el.x * W, y: el.y * H, w: el.w * W, h: el.h * H });

  // ---------------------------------------------------------------- render
  let renderSeq = 0;
  let asnFailedAt = 0;
  async function render() {
    if (!cfg) return;
    const seq = ++renderSeq;
    await Promise.all([fontsReady, iconsReady]);
    // an ASN label needs its number, however the design was opened (layout, My designs, history, free layout)
    if (usesAsn() && !currentAsn && Date.now() - asnFailedAt > 10000) {
      if (!(await fetchAsn())) asnFailedAt = Date.now();
      if (seq !== renderSeq) return;
    }
    const { w, h, size, mmW, mmH, dpi } = sizeDots();
    const off = document.createElement("canvas");
    off.width = w; off.height = h;
    const ctx = off.getContext("2d");
    const fg = state.invert ? "#fff" : "#000", bg = state.invert ? "#000" : "#fff";
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);
    const errors = [];
    const els = state.mode === "free" ? state.elements.map((e) => ({ el: e, box: toDots(e, w, h) }))
      : templateElements(state, w, h, dpi).map((e) => ({ el: e, box: e }));
    for (const { el, box } of els) {
      try { await drawElement(ctx, el, box, fg, bg, dpi); } catch (e) { errors.push(e.message); }
    }
    if (seq !== renderSeq) return;                             // a newer render started meanwhile
    const ink = state.invert ? 255 : 0;
    let blank = true;
    const img = ctx.getImageData(0, 0, w, h), d = img.data;      // 1-bit: exactly what the printer gets
    for (let i = 0; i < d.length; i += 4) {
      const v = (d[i] * 299 + d[i + 1] * 587 + d[i + 2] * 114) / 1000 < 128 ? 0 : 255;
      d[i] = d[i + 1] = d[i + 2] = v; d[i + 3] = 255;
      if (v === ink) blank = false;
    }
    canvas.width = w; canvas.height = h;
    canvas.getContext("2d").putImageData(img, 0, 0);
    canvas.dataset.size = size;
    canvas.dataset.blank = blank ? "1" : "";
    $("canvasWrap").classList.toggle("wide", mmW >= mmH);
    $("designError").textContent = [...new Set(errors)].join(" · ");
    $("designInfo").textContent = `${fmtSize(size)} · ${w} × ${h} dots at ${dpi} dpi – this is exactly what will be printed.` +
      (usesAsn() && currentAsn ? asnRange() : "");
    drawOverlay();
  }
  /* Redraw soon. Keeps redrawing during continuous changes (typing, sliders) instead of waiting for a pause. */
  let timer = 0, again = false;
  function later() {
    if (timer) { again = true; return; }
    timer = setTimeout(async () => {
      again = false;
      try { await render(); } finally { timer = 0; if (again) later(); }
    }, 25);
  }

  /* While dragging, the label is not rendered from scratch: everything below and above the dragged element is
     drawn once into a layer, and each screen refresh only puts the three layers together. */
  function newLayer(w, h) {
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    return c;
  }
  function sharpen(c) {                                          // same hard edges as the 1-bit result
    const ctx = c.getContext("2d"), img = ctx.getImageData(0, 0, c.width, c.height), d = img.data;
    for (let i = 0; i < d.length; i += 4) {
      if (!d[i + 3]) continue;
      d[i] = d[i + 1] = d[i + 2] = d[i] < 128 ? 0 : 255; d[i + 3] = d[i + 3] < 128 ? 0 : 255;
    }
    ctx.putImageData(img, 0, 0);
    return c;
  }
  async function prepareLayers(index) {
    await Promise.all([fontsReady, iconsReady]);
    const { w, h, dpi } = sizeDots();
    const fg = state.invert ? "#fff" : "#000", bg = state.invert ? "#000" : "#fff";
    const elements = JSON.parse(JSON.stringify(state.elements)), el = elements[index];
    const paint = async (list, box) => {
      const c = newLayer(w, h), ctx = c.getContext("2d");
      for (const e of list) { try { await drawElement(ctx, e, box || toDots(e, w, h), fg, bg, dpi); } catch { /* shown by render() */ } }
      return sharpen(c);
    };
    const box = toDots(el, w, h);
    return { w, h, dpi, fg, bg, el, box, below: await paint(elements.slice(0, index)), above: await paint(elements.slice(index + 1)),
      own: await paint([el]), scratch: newLayer(w, h) };
  }
  function drawDrag() {
    if (!drag) return;
    drag.frame = 0;
    const l = drag.layers;
    if (!l || !drag.moved || canvas.width !== l.w || canvas.height !== l.h) return;
    const ctx = canvas.getContext("2d"), box = toDots(state.elements[drag.i], l.w, l.h);
    ctx.fillStyle = l.bg; ctx.fillRect(0, 0, l.w, l.h);
    ctx.drawImage(l.below, 0, 0);
    if (!drag.corner) ctx.drawImage(l.own, Math.round(box.x - l.box.x), Math.round(box.y - l.box.y));
    else if (l.el.type === "icon") {                             // scale the picture; drawn sharply on release
      const from = Math.min(l.box.w, l.box.h), to = Math.min(box.w, box.h);
      ctx.drawImage(l.own, l.box.x + (l.box.w - from) / 2, l.box.y + (l.box.h - from) / 2, from, from,
        box.x + (box.w - to) / 2, box.y + (box.h - to) / 2, to, to);
    } else {
      const sctx = l.scratch.getContext("2d");
      sctx.clearRect(0, 0, l.w, l.h);
      drawElement(sctx, l.el, box, l.fg, l.bg, l.dpi).catch(() => {});   // draws at once, only icons are asynchronous
      ctx.drawImage(l.scratch, 0, 0);
    }
    ctx.drawImage(l.above, 0, 0);
  }
  const dragFrame = () => { if (drag && !drag.frame) drag.frame = requestAnimationFrame(drawDrag); };
  function asnRange() {
    const n = +$("designCopies").value || 1;
    const manual = parseInt($("dAsnStart") ? $("dAsnStart").value : "", 10);
    if (manual > 0) return n > 1 ? ` Prints ${asnText(manual)} – ${asnText(manual + n - 1)} (chosen start).` : ` Prints ${asnText(manual)} (chosen number).`;
    return n > 1 ? ` Prints ${currentAsn.text} – ${asnText(currentAsn.number + n - 1)}.` : ` Next ASN: ${currentAsn.text}.`;
  }
  /* With ASN labels "Copies" means "labels with consecutive numbers". */
  function syncCopiesLabel() {
    const asn = usesAsn();
    $("designCopiesLabel").textContent = asn ? "Labels" : "Copies";
    $("designCopies").title = asn ? "Number of labels – each gets the next ASN" : "Copies of this label";
    const n = +$("designCopies").value || 1;
    if (!$("printDesign").disabled) $("printDesign").textContent = asn ? (n > 1 ? `Print ${n} ASN labels` : "Print ASN label") : "Print";
  }
  $("designCopies").addEventListener("input", () => { syncCopiesLabel(); later(); });
  $("dAsnStart").addEventListener("input", later);

  // ---------------------------------------------------------------- free layout: overlay, drag, resize
  const overlay = $("overlay");
  function drawOverlay() {
    if (state.mode !== "free") { overlay.innerHTML = ""; return; }
    overlay.innerHTML = state.elements.map((e, i) =>
      `<div class="el${i === selected ? " sel" : ""}" data-i="${i}" style="left:${e.x * 100}%;top:${e.y * 100}%;width:${e.w * 100}%;height:${e.h * 100}%">` +
      (i === selected ? ["nw", "ne", "sw", "se"].map((c) => `<span class="handle ${c}" data-handle="${c}"></span>`).join("") : "") + "</div>").join("") +
      '<div class="guide v" hidden></div><div class="guide h" hidden></div>';
  }

  /* Snap edges and centres to the label's centre and to the other elements. */
  const snapTargets = (pos, len, skip) => [0.5, ...state.elements.flatMap((e, j) => (j === skip ? [] : [e[pos], e[pos] + e[len] / 2, e[pos] + e[len]]))];
  function nearest(points, targets, tolerance) {
    let best = null;
    for (const t of targets) for (const p of points) {
      const d = t - p;
      if (Math.abs(d) <= tolerance && (!best || Math.abs(d) < Math.abs(best.d))) best = { d, at: t };
    }
    return best;
  }
  const between = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const snap = (v) => Math.round(v * 1000) / 1000;               // fine enough to follow the finger smoothly
  let drag = null;
  overlay.addEventListener("pointerdown", (e) => {
    if (typingIn(document.activeElement)) document.activeElement.blur();   // keys now mean the element, not the text field
    const target = e.target.closest(".el");
    if (!target) { if (selected !== -1) { selected = -1; drawOverlay(); renderProps(); renderElementList(); } return; }
    e.preventDefault();
    const i = +target.dataset.i, before = selected;
    if (i !== selected) { selected = i; drawOverlay(); renderProps(); renderElementList(); }
    const r = overlay.getBoundingClientRect();
    drag = { i, corner: e.target.dataset.handle || "", isNew: i !== before, sx: e.clientX, sy: e.clientY, rw: r.width, rh: r.height,
      start: { ...state.elements[i] }, moved: false, frame: 0, layers: null };
    const current = drag;                                        // ready by the time the finger moves
    prepareLayers(i).then((l) => { current.layers = l; if (drag === current && current.moved) dragFrame(); });
    overlay.setPointerCapture(e.pointerId);
  });
  overlay.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = (e.clientX - drag.sx) / drag.rw, dy = (e.clientY - drag.sy) / drag.rh;
    if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 3) return;
    if (!drag.moved) { drag.moved = true; renderSeq++; }           // a render still under way must not paint over it
    const el = state.elements[drag.i], s = drag.start;
    for (const [pos, len, delta, size, near, guide] of [["x", "w", dx, drag.rw, "w", ".guide.v"], ["y", "h", dy, drag.rh, "n", ".guide.h"]]) {
      const targets = e.altKey ? [] : snapTargets(pos, len, drag.i), tolerance = 4 / size;   // Alt: no snapping
      let hit;
      if (drag.corner) {                                         // the opposite corner stays where it is
        const start = s[pos], end = s[pos] + s[len], low = drag.corner.includes(near);
        const edge = snap((low ? start : end) + delta);
        hit = nearest([edge], targets, tolerance);
        const v = hit ? hit.at : edge;
        if (low) { el[pos] = between(v, 0, end - 0.03); el[len] = end - el[pos]; } else el[len] = between(v, start + 0.03, 1) - start;
      } else {
        const v = between(snap(s[pos] + delta), 0, 1 - s[len]);
        hit = nearest([v, v + s[len] / 2, v + s[len]], targets, tolerance);
        el[pos] = between(v + (hit ? hit.d : 0), 0, 1 - s[len]);
      }
      const g = overlay.querySelector(guide);
      g.hidden = !hit;
      if (hit) g.style[pos === "x" ? "left" : "top"] = hit.at * 100 + "%";
    }
    const div = overlay.querySelector(`.el[data-i="${drag.i}"]`);
    Object.assign(div.style, { left: el.x * 100 + "%", top: el.y * 100 + "%", width: el.w * 100 + "%", height: el.h * 100 + "%" });
    dragFrame();
  });
  const endDrag = () => {
    if (!drag) return;
    const { moved, isNew } = drag;
    cancelAnimationFrame(drag.frame);
    drag = null;
    overlay.querySelectorAll(".guide").forEach((g) => (g.hidden = true));
    if (moved) { store(); renderProps(); render(); }
    else if (isNew && innerWidth < 1000) scrollBelowPreview($("props"), true);   // tapped: show its settings
  };
  overlay.addEventListener("dblclick", () => { const t = $("pText") || $("pData") || $("pSsid"); if (t) { t.focus(); t.select(); } });
  overlay.addEventListener("pointerup", endDrag);
  overlay.addEventListener("pointercancel", endDrag);

  // ---------------------------------------------------------------- undo / redo
  /* store() records every change of the design – typing, templates, opening another design, free layout – so
     nothing is lost by a wrong tap. Quick changes of the same field become one step. */
  const undoStack = [], redoStack = [];
  const snapshot = () => JSON.stringify({ name: openName, state });
  let last = snapshot(), lastKind = "", lastAt = 0;
  function store() {
    const now = snapshot();
    if (now !== last) {
      const a = JSON.parse(last), b = JSON.parse(now);
      const structural = a.name !== b.name || a.state.elements.length !== b.state.elements.length;   // always its own step
      const kind = structural ? "" : [...Object.keys(b.state).filter((k) => JSON.stringify(a.state[k]) !== JSON.stringify(b.state[k]))].join();
      if (!kind || kind !== lastKind || Date.now() - lastAt > 800 || !undoStack.length) undoStack.push(last);
      if (undoStack.length > 100) undoStack.shift();
      redoStack.length = 0;
      last = now; lastKind = kind; lastAt = Date.now();
    }
    persist();
  }
  function persist() {
    localStorage.setItem("labelprint.design", JSON.stringify(state));
    localStorage.setItem("labelprint.designName", openName);
    $("undo").disabled = !undoStack.length;
    $("redo").disabled = !redoStack.length;
    syncSave();
  }
  function travel(from, to) {
    if (!from.length) return;
    if (document.activeElement) document.activeElement.blur();   // the form skips the focused field
    to.push(snapshot());
    last = from.pop(); lastKind = "";
    const s = JSON.parse(last);
    state = s.state;
    if (s.name !== openName) { openName = s.name; $("designName").value = openName; }
    if (selected >= state.elements.length || state.mode !== "free") selected = -1;
    persist(); syncForm(); later(); markDesign();
  }
  $("undo").onclick = () => travel(undoStack, redoStack);
  $("redo").onclick = () => travel(redoStack, undoStack);

  // ---------------------------------------------------------------- free layout: element list & properties
  const elLabel = (e) => e.type === "text" ? (fill(e.text).split("\n")[0].slice(0, 18) || "Text")
    : e.type === "icon" ? `Icon: ${e.name || "none"}` : e.type === "wifi" ? `Wi-Fi: ${e.wifi.ssid || "?"}`
    : e.type === "qr" ? "QR code" : e.type === "barcode" ? `Barcode ${e.data || ""}` : e.filled ? "Filled box" : "Frame";

  function renderElementList() {
    $("elementList").innerHTML = state.elements.map((e, i) =>
      `<span class="chip pick${i === selected ? " on" : ""}" role="button" tabindex="0" data-i="${i}">${svgTag(ELEMENT_TYPES[e.type].icon, 16)} ${esc(elLabel(e))}</span>`).join("")
      || '<span class="hint">No elements – add one above.</span>';
    $("elementList").querySelectorAll(".chip").forEach((c) => (c.onclick = () => { selected = +c.dataset.i; renderElementList(); renderProps(); drawOverlay(); }));
  }

  function newElement(type) {
    const base = { type, x: 0.3, y: 0.3, w: 0.4, h: 0.4 };
    if (type === "text") return { ...base, y: 0.4, h: 0.2, text: "Text", weight: 700, align: "center" };
    if (type === "icon") return { ...base, name: state.icon || "star" };
    if (type === "qr") return { ...base, data: "https://example.com" };
    if (type === "wifi") return { ...base, wifi: { ssid: "", pass: "", sec: "WPA", hidden: false } };
    if (type === "barcode") return { ...base, x: 0.1, w: 0.8, h: 0.35, data: "12345678" };
    return { ...base, x: 0.03, y: 0.03, w: 0.94, h: 0.94, line: 0.8, radius: 2, filled: false };
  }
  function updateEl(changes) {
    if (selected < 0) return;
    Object.assign(state.elements[selected], changes);
    store(); later(); renderElementList();
  }

  function renderProps() {
    const p = $("props");
    if (state.mode !== "free" || selected < 0 || !state.elements[selected]) { p.innerHTML = ""; return; }
    const e = state.elements[selected];
    const { mmW, mmH } = sizeDots();
    const mm = (v, total) => (v * total).toFixed(1);
    let html = `<div class="propsHead"><b>${ELEMENT_TYPES[e.type].name}</b></div>`;
    if (e.type === "text") html += `<label>Text</label><textarea id="pText" rows="2">${esc(e.text)}</textarea>
      <div class="row"><div><label>Weight</label><select id="pWeight"><option value="400">Regular</option><option value="700">Bold</option><option value="900">Black</option></select></div>
      <div><label>Align</label><select id="pAlign"><option value="left">Left</option><option value="center">Center</option><option value="right">Right</option></select></div></div>
      <label>Size <span id="pPtVal">${ptLabel(e.pt || 0)}</span></label><input id="pPt" type="range" min="0" max="96" step="1" value="${e.pt || 0}">
      <p class="hint">Left end = Auto (fills the box). A fixed size wraps inside the box width.</p>`;
    if (e.type === "icon") html += `<label>Icon</label><button type="button" class="alt iconBtn" id="pIcon" style="margin:0">${e.name ? svgTag(e.name, 22) : ""}<span>${esc(e.name || "Choose icon")}</span></button>`;
    if (e.type === "qr") html += `<label>QR content</label><input id="pData" value="${esc(e.data)}" autocapitalize="none" autocorrect="off">`;
    if (e.type === "barcode") html += `<label>Barcode (Code 128)</label><input id="pData" value="${esc(e.data)}" autocapitalize="none" autocorrect="off">`;
    if (e.type === "wifi") html += `<div class="row"><div><label>Network name (SSID)</label><input id="pSsid" value="${esc(e.wifi.ssid)}" autocapitalize="none" autocorrect="off"></div>
      <div class="narrow" style="flex-basis:8rem"><label>Security</label><select id="pSec"><option value="WPA">WPA/WPA2/WPA3</option><option value="WEP">WEP</option><option value="nopass">None</option></select></div></div>
      <label>Password</label><input id="pPass" value="${esc(e.wifi.pass)}" autocapitalize="none" autocorrect="off" spellcheck="false">
      <div class="toggles"><label class="toggle"><input type="checkbox" id="pHidden"${e.wifi.hidden ? " checked" : ""}> Hidden network</label></div>`;
    if (e.type === "box") html += `<div class="row"><div><label>Line (mm)</label><input id="pLine" type="number" step="0.1" min="0.2" max="5" value="${e.line}"></div>
      <div><label>Corner radius (mm)</label><input id="pRadius" type="number" step="0.5" min="0" max="20" value="${e.radius}"></div></div>
      <div class="toggles"><label class="toggle"><input type="checkbox" id="pFilled"${e.filled ? " checked" : ""}> Filled</label></div>`;
    html += `<label>Position &amp; size (mm)</label>
      <div class="row geo"><div><input id="gX" type="number" step="0.5" value="${mm(e.x, mmW)}" aria-label="X"><small>X</small></div>
        <div><input id="gY" type="number" step="0.5" value="${mm(e.y, mmH)}" aria-label="Y"><small>Y</small></div>
        <div><input id="gW" type="number" step="0.5" value="${mm(e.w, mmW)}" aria-label="Width"><small>Width</small></div>
        <div><input id="gH" type="number" step="0.5" value="${mm(e.h, mmH)}" aria-label="Height"><small>Height</small></div></div>
      <div class="nudge">
        <button type="button" class="alt" data-n="-1,0" title="Left">←</button><button type="button" class="alt" data-n="0,-1" title="Up">↑</button>
        <button type="button" class="alt" data-n="0,1" title="Down">↓</button><button type="button" class="alt" data-n="1,0" title="Right">→</button>
        <button type="button" class="alt" data-s="-1" title="Smaller">−</button><button type="button" class="alt" data-s="1" title="Bigger">+</button>
        <button type="button" class="alt" data-c="h" title="Center horizontally">⇹</button><button type="button" class="alt" data-c="v" title="Center vertically">⇳</button>
      </div>
      <div class="btns three"><button type="button" class="alt" id="pDup">Duplicate</button><button type="button" class="alt" id="pFront">To front</button>
        <button type="button" class="alt" id="pBack">To back</button><button type="button" class="danger" id="pDel">Delete</button></div>`;
    p.innerHTML = html;

    const on = (id, ev, fn) => { const el = $(id); if (el) el.addEventListener(ev, fn); };
    if ($("pWeight")) $("pWeight").value = e.weight || 400;
    if ($("pAlign")) $("pAlign").value = e.align || "left";
    if ($("pSec")) $("pSec").value = e.wifi.sec || "WPA";
    const typed = (fn) => () => { fn(); store(); later(); renderElementList(); };
    on("pText", "input", typed(() => (e.text = $("pText").value)));
    on("pData", "input", typed(() => (e.data = $("pData").value)));
    on("pSsid", "input", typed(() => (e.wifi.ssid = $("pSsid").value)));
    on("pPass", "input", typed(() => (e.wifi.pass = $("pPass").value)));
    on("pWeight", "change", () => updateEl({ weight: +$("pWeight").value }));
    on("pPt", "input", typed(() => { e.pt = +$("pPt").value; $("pPtVal").textContent = ptLabel(e.pt); }));
    on("pAlign", "change", () => updateEl({ align: $("pAlign").value }));
    on("pSec", "change", () => updateEl({ wifi: { ...e.wifi, sec: $("pSec").value } }));
    on("pHidden", "change", () => updateEl({ wifi: { ...e.wifi, hidden: $("pHidden").checked } }));
    on("pLine", "change", () => updateEl({ line: Math.max(0.2, +$("pLine").value || 0.6) }));
    on("pRadius", "change", () => updateEl({ radius: Math.max(0, +$("pRadius").value || 0) }));
    on("pFilled", "change", () => updateEl({ filled: $("pFilled").checked }));
    on("pIcon", "click", () => openIcons((name) => updateEl({ name })));
    const geo = () => {
      const x = (+$("gX").value || 0) / mmW, y = (+$("gY").value || 0) / mmH;
      const w = Math.max(0.5, +$("gW").value || 1) / mmW, h = Math.max(0.5, +$("gH").value || 1) / mmH;
      updateEl({ x: Math.max(0, Math.min(1 - w, x)), y: Math.max(0, Math.min(1 - h, y)), w: Math.min(1, w), h: Math.min(1, h) });
      drawOverlay();
    };
    ["gX", "gY", "gW", "gH"].forEach((id) => on(id, "change", geo));
    p.querySelectorAll("[data-n]").forEach((b) => (b.onclick = () => {
      const [dx, dy] = b.dataset.n.split(",").map(Number);
      updateEl({ x: Math.max(0, Math.min(1 - e.w, e.x + dx * 0.5 / mmW)), y: Math.max(0, Math.min(1 - e.h, e.y + dy * 0.5 / mmH)) });
      drawOverlay(); renderProps();
    }));
    p.querySelectorAll("[data-s]").forEach((b) => (b.onclick = () => {
      const k = +b.dataset.s * 0.5;                              // grow/shrink by 0.5 mm on every side, around the centre
      const w = Math.max(1 / mmW, Math.min(1, e.w + 2 * k / mmW)), h = Math.max(1 / mmH, Math.min(1, e.h + 2 * k / mmH));
      updateEl({ x: Math.max(0, Math.min(1 - w, e.x - (w - e.w) / 2)), y: Math.max(0, Math.min(1 - h, e.y - (h - e.h) / 2)), w, h });
      drawOverlay(); renderProps();
    }));
    p.querySelectorAll("[data-c]").forEach((b) => (b.onclick = () => {
      updateEl(b.dataset.c === "h" ? { x: (1 - e.w) / 2 } : { y: (1 - e.h) / 2 });
      drawOverlay(); renderProps();
    }));
    on("pDup", "click", () => {
      const copy = JSON.parse(JSON.stringify(e));
      copy.x = Math.min(1 - copy.w, copy.x + 0.04); copy.y = Math.min(1 - copy.h, copy.y + 0.04);
      state.elements.push(copy); selected = state.elements.length - 1;
      store(); later(); renderElementList(); renderProps(); drawOverlay();
    });
    const reorder = (front) => {
      const [it] = state.elements.splice(selected, 1);
      if (front) state.elements.push(it); else state.elements.unshift(it);
      selected = front ? state.elements.length - 1 : 0;
      store(); later(); renderElementList(); renderProps();
    };
    on("pFront", "click", () => reorder(true));
    on("pBack", "click", () => reorder(false));
    on("pDel", "click", () => {
      state.elements.splice(selected, 1); selected = -1;
      store(); later(); renderElementList(); renderProps();
    });
  }

  /* Phones: the preview sticks to the top, so bring a card into view right below it. */
  function scrollBelowPreview(el, onlyIfHidden = false) {
    const covered = $("designPreviewCard").offsetHeight + 12, top = el.getBoundingClientRect().top;
    if (onlyIfHidden && top >= covered && top < innerHeight - 200) return;
    scrollTo({ top: top + scrollY - covered, behavior: "smooth" });
  }

  function enterFree() {
    const { w, h, dpi } = sizeDots();
    state.elements = templateElements(state, w, h, dpi).map((e) => toFrac(e, w, h));
    state.mode = "free";
    selected = -1;
    store(); syncForm(); later();
    if (innerWidth < 1000) scrollBelowPreview($("elementsCard"));
  }
  $("customize").onclick = enterFree;
  $("backToTemplate").onclick = () => {
    state.mode = "template"; state.elements = []; selected = -1;
    store(); syncForm(); later();
    toast("Back to the template – Undo restores your layout");
  };

  // ---------------------------------------------------------------- form (template mode)
  const fieldInputs = { title: "dTitle", subtitle: "dSubtitle", text: "dText", qr: "dQr", barcode: "dBarcode", ssid: "dSsid", pass: "dPass" };

  function syncForm() {
    const free = state.mode === "free";
    $("templates").querySelectorAll("button").forEach((b) => b.classList.toggle("on", !free && b.dataset.t === state.template));
    const fields = TEMPLATES[state.template].fields;
    document.querySelectorAll("#design [data-field]").forEach((el) => (el.hidden = !fields.includes(el.dataset.field)));
    for (const [k, id] of Object.entries(fieldInputs)) if (document.activeElement !== $(id)) $(id).value = state[k] || "";
    $("dSec").value = state.sec; $("dHidden").checked = state.hidden; $("dShowPass").checked = state.showPass;
    $("designAlign").value = state.align;
    $("designBorder").checked = state.border;
    $("designInvert").checked = state.invert;
    $("designHeavy").checked = state.heavy;
    $("titlePt").value = state.titlePt || 0; $("titlePtVal").textContent = ptLabel(state.titlePt || 0);
    $("textPt").value = state.textPt || 0; $("textPtVal").textContent = ptLabel(state.textPt || 0);
    $("iconName").textContent = state.icon || "No icon";
    $("iconPreview").innerHTML = state.icon && icons[state.icon] ? svgTag(state.icon, 22) : "";
    if (cfg) $("designSize").value = sizeDots().size;
    // template-only controls vs. free layout controls
    $("contentCard").hidden = free;
    $("elementsCard").hidden = !free;
    $("customize").hidden = free;
    $("freeBar").hidden = !free;
    document.querySelectorAll("#design .tplOnly").forEach((el) => (el.hidden = free));
    $("alignSeg").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.align === state.align));
    $("canvasWrap").classList.toggle("free", free);
    syncCopiesLabel();
    if (free) { renderElementList(); renderProps(); }
    drawOverlay();
  }
  const svgTag = (name, px) => `<svg viewBox="0 0 24 24" width="${px}" height="${px}" fill="none" stroke="currentColor" stroke-width="2" ` +
    `stroke-linecap="round" stroke-linejoin="round">${icons[name] ? icons[name].svg : ""}</svg>`;
  function set(changes) { Object.assign(state, changes); store(); syncForm(); later(); }

  for (const [k, id] of Object.entries(fieldInputs)) $(id).addEventListener("input", () => set({ [k]: $(id).value }));
  $("dSec").onchange = () => set({ sec: $("dSec").value });
  $("dHidden").onchange = () => set({ hidden: $("dHidden").checked });
  $("dShowPass").onchange = () => set({ showPass: $("dShowPass").checked });
  $("designAlign").onchange = () => set({ align: $("designAlign").value });
  $("alignSeg").querySelectorAll("button").forEach((b) => (b.onclick = () => set({ align: b.dataset.align })));
  $("designBorder").onchange = () => set({ border: $("designBorder").checked });
  $("designInvert").onchange = () => set({ invert: $("designInvert").checked });
  $("designHeavy").onchange = () => set({ heavy: $("designHeavy").checked });
  $("titlePt").oninput = () => set({ titlePt: +$("titlePt").value });
  $("textPt").oninput = () => set({ textPt: +$("textPt").value });
  $("designSize").onchange = () => set({ size: $("designSize").value });

  function buildTemplates() {
    $("templates").innerHTML = Object.entries(TEMPLATES).map(([id, t]) =>
      `<button type="button" class="alt" data-t="${id}">${svgTag(t.icon, 22)}<span>${t.name}</span></button>`).join("");
    $("templates").querySelectorAll("button").forEach((b) => (b.onclick = () => {
      const wasFree = state.mode === "free";
      selected = -1;
      // the placeholder title of a fresh design makes no sense on a Wi-Fi label
      set({ template: b.dataset.t, mode: "template", elements: [], ...(b.dataset.t === "wifi" && state.title === DEFAULT.title ? { title: "" } : {}) });
      if (wasFree) toast("Layout replaced – Undo restores yours");
      if (b.dataset.t === "asn") fetchAsn().then(later);
    }));
    $("addBar").innerHTML = Object.entries(ELEMENT_TYPES).map(([t, d]) =>
      `<button type="button" class="alt" data-add="${t}">${svgTag(d.icon, 18)}<span>${d.name}</span></button>`).join("");
    $("addBar").querySelectorAll("button").forEach((b) => (b.onclick = () => {
      const el = newElement(b.dataset.add);
      if (el.type === "box") { state.elements.unshift(el); selected = 0; }   // behind the rest, which stays tappable
      else { state.elements.push(el); selected = state.elements.length - 1; }
      store(); later(); renderElementList(); renderProps(); drawOverlay();
    }));
  }

  // ---------------------------------------------------------------- icon picker (template icon or a free element)
  let pickCallback = null;
  function showIcons(filter = "") {
    const f = filter.trim().toLowerCase();
    const current = pickCallback ? null : state.icon;
    const words = f.split(/\s+/).filter(Boolean);
    const names = Object.keys(icons).filter((n) => words.every((w) => icons[n].tags.includes(w) || n.includes(w)));
    $("iconGrid").innerHTML = '<button type="button" class="alt" data-icon=""><svg viewBox="0 0 24 24" width="28" height="28"></svg><span>none</span></button>' +
      names.map((n) => `<button type="button" class="alt${n === current ? " on" : ""}" data-icon="${n}" title="${n}">${svgTag(n, 28)}<span>${n.replace(/-/g, " ")}</span></button>`).join("") +
      (names.length ? "" : '<p class="hint" style="grid-column:1/-1">No icon found – try another (English) word.</p>');
    $("iconGrid").querySelectorAll("button").forEach((b) => (b.onclick = () => {
      const name = b.dataset.icon;
      if (pickCallback) { pickCallback(name); renderProps(); } else set({ icon: name });
      closeIcons();
    }));
  }
  function openIcons(callback = null) {
    pickCallback = callback;
    $("iconModal").hidden = false; $("iconSearch").value = ""; showIcons();
    if (matchMedia("(pointer: fine)").matches) $("iconSearch").focus();
  }
  function closeIcons() { $("iconModal").hidden = true; pickCallback = null; }
  $("iconBtn").onclick = () => openIcons();
  $("iconClose").onclick = closeIcons;
  $("iconModal").onclick = (e) => { if (e.target === $("iconModal")) closeIcons(); };
  $("iconSearch").oninput = () => showIcons($("iconSearch").value);
  addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("iconModal").hidden) closeIcons(); });

  // ---------------------------------------------------------------- print & saved designs
  $("printDesign").onclick = async () => (await ensurePrinterReady($("printDesign"), sizeDots().size)) && busy($("printDesign"), async () => {
    const copies = +$("designCopies").value || 1;
    if (usesAsn()) {                                             // consecutive numbers, starting at a freshly fetched one
      if (!(await fetchAsn())) throw new Error($("designError").textContent || "Could not get the next ASN");
      const manual = parseInt($("dAsnStart").value, 10);
      if (manual > 0 && manual < currentAsn.number &&
          !confirm(`${asnText(manual)} was already printed${currentAsn.source === "paperless" ? " or is used in Paperless" : ""}. Print it again?`)) return;
      const start = manual > 0 ? manual : currentAsn.number;
      let last = null;
      for (let i = 0; i < copies; i++) {
        currentAsn = { ...currentAsn, number: start + i, text: asnText(start + i) };
        const keep = $("dAsnStart").value; $("dAsnStart").value = "";   // render the loop's number, not the field
        await render();
        $("dAsnStart").value = keep;
        if ($("designError").textContent) throw new Error($("designError").textContent);
        last = await api("/api/print-image", { method: "POST", json: {
          png: canvas.toDataURL("image/png"), size: canvas.dataset.size, copies: 1, asn: currentAsn.number,
          title: currentAsn.text, design: state } });
      }
      const printedText = currentAsn.text;
      $("dAsnStart").value = "";                                  // back to "next free number"
      printed(last);
      if (last.result !== "dry-run") toast(copies > 1 ? `Printed ${copies} ASN labels up to ${printedText}` : `Printed ${printedText}`);
      await fetchAsn(); later();
      return;
    }
    await render();
    if ($("designError").textContent) throw new Error($("designError").textContent);
    if (canvas.dataset.blank) throw new Error("The label is empty – add some content first");
    // the label's own title first; the design name only while the loaded design is unchanged
    const name = openName, clean = isSaved();
    const title = fill(state.title).split("\n")[0].trim() || (clean ? name : "") ||
      (state.mode === "free" ? "Custom label" : TEMPLATES[state.template].name);
    printed(await api("/api/print-image", { method: "POST", json: {
      png: canvas.toDataURL("image/png"), size: canvas.dataset.size, copies, title, design: state } }));
  });

  // same key order on both sides, so designs saved by older versions compare correctly
  const normal = (d) => JSON.stringify(Object.keys(DEFAULT).map((k) => (d[k] === undefined ? DEFAULT[k] : d[k])));
  const isSaved = () => !!designs[openName] && normal(designs[openName]) === normal(state);
  function syncSave() {
    const name = $("designName").value.trim(), clean = name === openName && isSaved();
    $("saveDesign").textContent = clean ? "Saved ✓" : designs[name] ? "Update" : "Save";
    $("saveDesign").disabled = clean;
    $("saveHint").textContent = !openName || !designs[openName] ? "" : clean ? "" : isSaved() ? "" : `"${openName}" has unsaved changes.`;
  }
  function markDesign() {
    $("designList").querySelectorAll(".chip[data-name]").forEach((c) => c.classList.toggle("on", c.dataset.name === openName));
    syncSave();
  }
  /* Open a design ("" = not a saved one). The previous one stays reachable with Undo. */
  function openDesign(design, name) {
    state = { ...DEFAULT, ...JSON.parse(JSON.stringify(design)) };
    openName = name; $("designName").value = name;
    selected = -1; lastKind = "";
    store(); syncForm(); render(); markDesign();
  }

  async function loadDesigns() {
    designs = await api("/api/designs");
    const names = Object.keys(designs).sort((a, b) => a.localeCompare(b));
    $("designList").innerHTML = '<span class="chip pick new" role="button" tabindex="0" data-new="1">+ New</span>' +
      names.map((n) => `<span class="chip pick" role="button" tabindex="0" data-name="${esc(n)}">${esc(n)}<button data-del="${esc(n)}" title="Delete" aria-label="Delete ${esc(n)}">×</button></span>`).join("");
    markDesign();
    $("designList").querySelectorAll(".chip").forEach((c) => (c.onclick = (e) => {
      if (e.target.dataset.del) return;
      if (c.dataset.new) return openDesign({ size: state.size, title: "" }, "");
      openDesign(designs[c.dataset.name], c.dataset.name);
      if (innerWidth < 1000) scrollTo({ top: $("designPreviewCard").offsetTop, behavior: "smooth" });
    }));
    $("designList").querySelectorAll("button[data-del]").forEach((b) => (b.onclick = async () => {
      if (!confirm(`Delete design "${b.dataset.del}"?`)) return;
      try { await api("/api/designs/" + encodeURIComponent(b.dataset.del), { method: "DELETE" }); toast("Design deleted"); loadDesigns(); }
      catch (e) { toast(e.message, "err"); }
    }));
  }
  $("saveDesign").onclick = async () => {
    const name = $("designName").value.trim();
    if (!name) return toast("Enter a name for the design", "err");
    if (designs[name] && name !== openName && !confirm(`Overwrite the saved design "${name}"?`)) return;
    try { await api("/api/designs/" + encodeURIComponent(name), { method: "PUT", json: state }); toast(designs[name] ? "Design updated" : "Design saved"); openName = name; last = snapshot(); await loadDesigns(); persist(); }
    catch (e) { toast(e.message, "err"); }
  };
  $("designName").addEventListener("input", syncSave);
  $("designName").addEventListener("keydown", (e) => { if (e.key === "Enter" && !$("saveDesign").disabled) $("saveDesign").click(); });
  $("designName").value = openName;
  $("exportDesigns").onclick = async () => {
    try {
      const r = await api("/api/designs.json", { raw: true });
      const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(await r.blob()), download: "labelprint-designs.json" });
      a.click(); URL.revokeObjectURL(a.href);
    } catch (e) { toast(e.message, "err"); }
  };
  $("importDesigns").onclick = () => $("importDesignsFile").click();
  $("importDesignsFile").onchange = async (e) => {
    const f = e.target.files[0]; e.target.value = "";
    if (!f) return;
    try { const j = await api("/api/designs/import", { method: "POST", json: JSON.parse(await f.text()) }); toast(`${j.imported} design(s) imported`); loadDesigns(); }
    catch (err) { toast("Import failed: " + err.message, "err"); }
  };

  // ---------------------------------------------------------------- keyboard (PC)
  const typingIn = (t) => t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));
  addEventListener("keydown", (e) => {
    if (!$("design").classList.contains("on") || !$("iconModal").hidden) return;
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === "p") {
      e.preventDefault();
      const n = +$("designCopies").value || 1;
      if (confirm(`Print ${n} × ${fmtSize(sizeDots().size)} label${n > 1 ? "s" : ""}?`)) $("printDesign").click();
      return;
    }
    if (typingIn(e.target)) return;                             // fields keep the browser's own undo
    if (e.target.matches && e.target.matches(".chip.pick") && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); e.target.click(); return; }
    const key = e.key.toLowerCase();
    if (mod && (key === "y" || (key === "z" && e.shiftKey))) { e.preventDefault(); $("redo").click(); return; }
    if (mod && key === "z") { e.preventDefault(); $("undo").click(); return; }
    if (state.mode !== "free") return;
    if (selected < 0) return;
    if (mod && key === "d") { e.preventDefault(); $("pDup").click(); return; }
    const el = state.elements[selected];
    const { mmW, mmH } = sizeDots();
    const step = e.shiftKey ? 5 : 0.5;
    const moves = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (moves[e.key]) {
      e.preventDefault();
      const [dx, dy] = moves[e.key];
      updateEl({ x: Math.max(0, Math.min(1 - el.w, el.x + dx * step / mmW)), y: Math.max(0, Math.min(1 - el.h, el.y + dy * step / mmH)) });
      drawOverlay(); renderProps();
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      state.elements.splice(selected, 1); selected = -1;
      store(); later(); renderElementList(); renderProps(); drawOverlay();
    } else if (e.key === "Escape") { selected = -1; drawOverlay(); renderProps(); renderElementList(); }
  });

  // ---------------------------------------------------------------- public hooks for app.js
  window.designer = {
    render,
    load(design, name = "") {
      openDesign(design, name);
    },
    sizesChanged() {
      buildTemplates();
      if (usesAsn() && !currentAsn) fetchAsn().then(later);
      $("designSize").innerHTML = cfg.label_sizes.map((s) => `<option value="${s}">${fmtSize(s)}</option>`).join("");
      if (!state.size || !cfg.label_sizes.includes(state.size)) { state.size = cfg.label_sizes[cfg.label_sizes.length - 1]; if (!undoStack.length) last = snapshot(); }
      syncForm(); later();
    },
  };

  iconsReady.then(() => { buildTemplates(); syncForm(); if (cfg) window.designer.sizesChanged(); });
  loadDesigns().catch(() => {});
})();
