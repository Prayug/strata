/* Everything the page does after it has loaded: read-outs on the charts, sorting and filtering the big table, the light and dark switch, opening
   what a link points to, and opening the fold-outs for printing. It loads nothing. Without it every figure is still readable. */
(function () {
  "use strict";
  var d = document, root = d.documentElement, slice = Array.prototype.slice;
  function one(s, e) { return (e || d).querySelector(s); }
  function all(s, e) { return slice.call((e || d).querySelectorAll(s)); }
  function on(e, names, f) { names.split(" ").forEach(function (n) { e.addEventListener(n, f); }); }
  root.classList.add("js");

  /* light, dark, or as the Mac says */
  var th = one("#theme"), modes = ["", "light", "dark"], words = [": as this Mac", ": light", ": dark"], at = 0;
  if (th) th.addEventListener("click", function () { at = (at + 1) % 3; if (modes[at]) root.setAttribute("data-theme", modes[at]); else root.removeAttribute("data-theme"); one("span", th).textContent = words[at]; });

  /* read-out */
  var tip = d.createElement("div"); tip.className = "tip"; tip.setAttribute("role", "status"); tip.hidden = true; d.body.appendChild(tip);
  function show(title, rows, x, y) {
    tip.textContent = ""; var h = d.createElement("div"); h.textContent = title; tip.appendChild(h);
    rows.forEach(function (r) { var l = d.createElement("div"); if (r[2]) { var k = d.createElement("i"); k.style.setProperty("--k", "var(" + r[2] + ")"); l.appendChild(k); } var b = d.createElement("b"); b.textContent = r[0]; l.appendChild(b); l.appendChild(d.createTextNode(r[1] || "")); tip.appendChild(l); });
    tip.hidden = false; var w = tip.offsetWidth, g = tip.offsetHeight, vw = root.clientWidth, left = x + 14; if (left + w > vw - 6) left = x - w - 14; if (left < 6) left = 6; var t = y - g - 12; if (t < 6) t = y + 16; tip.style.left = left + "px"; tip.style.top = t + "px";
  }
  function hide() { tip.hidden = true; all(".xh").forEach(function (l) { l.setAttribute("visibility", "hidden"); }); }

  /* line charts: the hairline finds the date, one read-out names every line */
  all("svg[data-h]").forEach(function (s) {
    var h = null, i = -1, xh = one(".xh", s);
    function load() { if (!h) h = JSON.parse(s.getAttribute("data-h")); return h; }
    function put(k) {
      load(); i = Math.max(0, Math.min(h.x.length - 1, k)); var r = s.getBoundingClientRect(), px = h.x[i] / 10000;
      xh.setAttribute("x1", px * 100 + "%"); xh.setAttribute("x2", px * 100 + "%"); xh.setAttribute("visibility", "visible");
      show(h.d[i], h.s.map(function (q) { var v = q.v[i]; return [v === null ? "none" : (v > 0 && q.sign ? "+" : v < 0 ? "\u2212" : "") + Math.abs(v).toFixed(q.dec) + h.u, q.n, q.k]; }), r.left + px * r.width, r.top + 30);
    }
    function near(f) { load(); var a = 0, b = h.x.length - 1; while (b - a > 1) { var m = (a + b) >> 1; if (h.x[m] < f) a = m; else b = m; } return f - h.x[a] < h.x[b] - f ? a : b; }
    on(s, "pointermove pointerdown", function (e) { var r = s.getBoundingClientRect(); put(near((e.clientX - r.left) / r.width * 10000)); });
    on(s, "pointerleave blur", hide);
    s.addEventListener("focus", function () { if (i < 0) put(load().x.length - 1); else put(i); });
    s.addEventListener("keydown", function (e) { var n = load().x.length, st = e.shiftKey ? Math.ceil(n / 20) : 1; if (e.key === "ArrowLeft") put(i - st); else if (e.key === "ArrowRight") put(i + st); else if (e.key === "Escape") hide(); else return; e.preventDefault(); });
  });

  /* bars and cells: the mark itself answers */
  function parts(e) { var p = e.getAttribute("data-t").split("|"); show(p[0], [[p[1] || "", p[2] || ""]], 0, 0); return p; }
  d.addEventListener("pointermove", function (e) { var m = e.target.closest ? e.target.closest("[data-t]") : null; if (m) { var p = m.getAttribute("data-t").split("|"); show(p[0], [[p[1] || "", p[2] || ""]], e.clientX, e.clientY); } else if (!(e.target.closest && e.target.closest("svg[data-h]"))) { if (!tip.hidden) hide(); } });
  all("svg[data-k]").forEach(function (s) {
    var m = all("[data-t]", s), i = -1;
    function go(k) { i = Math.max(0, Math.min(m.length - 1, k)); var r = m[i].getBoundingClientRect(); parts(m[i]); var p = m[i].getAttribute("data-t").split("|"); show(p[0], [[p[1] || "", p[2] || ""]], r.left + r.width / 2, r.top); }
    s.addEventListener("focus", function () { if (m.length) go(i < 0 ? 0 : i); }); s.addEventListener("blur", hide);
    s.addEventListener("keydown", function (e) { if (e.key === "ArrowRight" || e.key === "ArrowDown") go(i + 1); else if (e.key === "ArrowLeft" || e.key === "ArrowUp") go(i - 1); else return; e.preventDefault(); });
  });
  on(window, "scroll", function () { if (!tip.hidden) hide(); });

  /* tables that sort */
  function val(c) { if (!c) return null; var v = c.getAttribute("data-v"); if (v === null) v = (c.firstElementChild && c.firstElementChild.tagName === "SPAN" ? c.firstElementChild : c).textContent; v = v.trim(); if (v === "" || v === "\u2014") return null; var lt = v.charAt(0) === "<", n = parseFloat(v.replace(/[<,%+$]/g, "").replace(/\u2212/g, "-")); return isNaN(n) || /^[A-Za-z]/.test(v) ? v.toLowerCase() : lt ? n / 2 : n; }
  all("table.sort").forEach(function (t) {
    all("thead th[data-s]", t).forEach(function (h) {
      var b = d.createElement("button"); b.type = "button"; while (h.firstChild) b.appendChild(h.firstChild); h.appendChild(b); h.title = "Sort by this column";
      b.addEventListener("click", function () {
        var i = slice.call(h.parentNode.children).indexOf(h), up = h.getAttribute("aria-sort") === "ascending" ? false : h.getAttribute("aria-sort") === "descending" ? true : h.getAttribute("data-s") !== "down", many = t.tBodies.length > 1;
        all("th[aria-sort]", t).forEach(function (o) { o.removeAttribute("aria-sort"); }); h.setAttribute("aria-sort", up ? "ascending" : "descending");
        var rows = many ? slice.call(t.tBodies) : slice.call(t.tBodies[0].rows), keyed = rows.map(function (r, n) { return [val((many ? r.rows[0] : r).cells[i]), n, r]; });
        keyed.sort(function (a, b) { if (a[0] === null || b[0] === null) return a[0] === b[0] ? a[1] - b[1] : a[0] === null ? 1 : -1; var c = typeof a[0] === "number" && typeof b[0] === "number" ? a[0] - b[0] : String(a[0]).localeCompare(String(b[0]), "en", { numeric: true }); return c === 0 ? a[1] - b[1] : up ? c : -c; });
        var home = many ? t : t.tBodies[0]; keyed.forEach(function (k) { home.appendChild(k[2]); }); t.parentNode.scrollTop = 0;
      });
    });
  });

  /* the table of everything tested: filters, search, fold-outs */
  var fam = one("table.fam"), bar = one("#ff");
  if (fam && bar) {
    var bodies = slice.call(fam.tBodies), sel = all("select", bar), box = one("input", bar), out = one(".count", bar), none = one("#fnone");
    var text = bodies.map(function (b) { return b.textContent.toLowerCase(); });
    var run = function () {
      var q = box.value.trim().toLowerCase().split(/\s+/).filter(Boolean), n = 0;
      bodies.forEach(function (b, i) { var ok = sel.every(function (s) { return !s.value || b.getAttribute("data-" + s.name) === s.value; }) && q.every(function (w) { return text[i].indexOf(w) >= 0; }); b.hidden = !ok; if (ok) n++; });
      out.textContent = n === bodies.length ? n + " shown" : n + " of " + bodies.length + " shown"; none.hidden = n > 0; fam.parentNode.scrollTop = 0;
    };
    sel.forEach(function (s) { s.addEventListener("change", run); }); box.addEventListener("input", run);
    one("#fclear").addEventListener("click", function () { sel.forEach(function (s) { s.value = ""; }); box.value = ""; run(); });
    fam.addEventListener("click", function (e) { var b = e.target.closest(".x"); if (!b) return; var m = b.closest("tbody").rows[1], o = m.classList.toggle("open"); b.setAttribute("aria-expanded", o ? "true" : "false"); });

    run();
  }

  /* a link opens the fold-out it points to */
  function reveal() { var id = decodeURIComponent(location.hash.slice(1)), e = id && d.getElementById(id); if (!e) return; for (var p = e; p; p = p.parentElement) if (p.tagName === "DETAILS") p.open = true; if (e.tagName === "DETAILS") e.scrollIntoView(); }
  window.addEventListener("hashchange", reveal); reveal();
  all("[data-all]").forEach(function (b) { b.addEventListener("click", function () { var o = b.getAttribute("data-all") === "1"; all("details.cand").forEach(function (c) { c.open = o; }); }); });

  /* paper shows everything */
  var shut = []; window.addEventListener("beforeprint", function () { shut = all("details.cand:not([open])"); shut.forEach(function (c) { c.open = true; }); }); window.addEventListener("afterprint", function () { shut.forEach(function (c) { c.open = false; }); });

  /* where am I */
  var links = all(".top nav a"), secs = links.map(function (a) { return d.getElementById(a.getAttribute("href").slice(1)); });
  function where() { var k = 0; secs.forEach(function (s, i) { if (s && s.getBoundingClientRect().top < 120) k = i; }); links.forEach(function (a, i) { if (i === k) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current"); }); }
  var due = false; window.addEventListener("scroll", function () { if (!due) { due = true; requestAnimationFrame(function () { due = false; where(); }); } }, { passive: true }); where();
})();
