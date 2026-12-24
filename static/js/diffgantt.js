// Draws the "before" and "after" charts with plain HTML boxes, so changed tasks can slide to their new place.
(function () {
  var D = JSON.parse(document.getElementById("diff-data").textContent);
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var ROW = 46, BAR = 32;                       // row height and bar height in pixels

  var lane = {};
  D.resources.forEach(function (r, i) { lane[r] = i; });
  var changed = {};
  D.changed.forEach(function (t) { changed[t] = true; });
  var beforeBy = {}, afterBy = {};
  D.before.forEach(function (a) { beforeBy[a.task] = a; });
  D.after.forEach(function (a) { afterBy[a.task] = a; });

  function el(cls, text) {
    var d = document.createElement("div");
    d.className = cls;
    if (text) d.textContent = text;
    return d;
  }
  function pct(h) { return (h / D.horizon * 100) + "%"; }
  function place(node, resource, start, end) {
    node.style.left = pct(start);
    node.style.width = pct(end - start);
    node.style.top = (lane[resource] * ROW + (ROW - BAR) / 2) + "px";
  }
  function tip(a) { return a.task + " " + a.name + " | " + a.resource + " | " + a.start + " to " + a.end + " h"; }

  // Builds the empty chart (lanes, grid lines, hour labels) and returns the area bars go into.
  function frame(id) {
    var root = document.getElementById(id);
    root.innerHTML = "";
    root.style.height = (D.resources.length * ROW + 24) + "px";
    var area = el("dg-area");
    area.style.height = (D.resources.length * ROW) + "px";
    root.appendChild(area);
    D.resources.forEach(function (r, i) {
      var lab = el("dg-label", r); lab.style.top = (i * ROW + 2) + "px"; root.appendChild(lab);
      var ln = el("dg-lane"); ln.style.top = (i * ROW + 2) + "px"; area.appendChild(ln);
    });
    for (var h = 0; h <= D.horizon; h += 2) {
      var g = el("dg-grid"); g.style.left = pct(h); g.style.height = (D.resources.length * ROW) + "px"; area.appendChild(g);
      var t = el("dg-tick", String(h)); t.style.left = pct(h); t.style.top = (D.resources.length * ROW + 4) + "px"; area.appendChild(t);
    }
    return { root: root, area: area };
  }

  function drawOutage(area) {
    if (!D.outage) return;
    var o = el("dg-bar out", "down");
    place(o, D.outage.resource, D.outage.from, D.outage.to);
    o.title = D.outage.resource + " unavailable " + D.outage.from + " to " + D.outage.to + " h";
    area.appendChild(o);
  }

  // BEFORE
  var fb = frame("dg-before");
  drawOutage(fb.area);
  D.before.forEach(function (a) {
    var b = el("dg-bar", a.task); place(b, a.resource, a.start, a.end); b.title = tip(a); fb.area.appendChild(b);
  });

  // AFTER (changed tasks in red, with a dashed ghost where they used to be)
  var fa = frame("dg-after");
  drawOutage(fa.area);
  var movers = {};
  D.after.forEach(function (a) {
    if (changed[a.task]) {
      var old = beforeBy[a.task];
      var g = el("dg-ghost"); place(g, old.resource, old.start, old.end); fa.area.appendChild(g);
    }
    var b = el("dg-bar" + (changed[a.task] ? " chg" : ""), a.task);
    place(b, a.resource, a.start, a.end); b.title = tip(a); fa.area.appendChild(b);
    if (changed[a.task]) movers[a.task] = b;
  });
  // Tasks that were dropped have no new place: show a red dashed box where they used to be.
  (D.dropped || []).forEach(function (a) {
    var g = el("dg-ghost dropped", a.task + " dropped");
    place(g, a.resource, a.start, a.end); g.title = a.task + " " + a.name + " is no longer scheduled"; fa.area.appendChild(g);
  });

  // Replay: put the red bars back in their old place, then let them slide to the new one.
  function replay() {
    var ids = Object.keys(movers);
    ids.forEach(function (t) {
      var o = beforeBy[t];
      movers[t].style.transition = "none";
      place(movers[t], o.resource, o.start, o.end);
    });
    void fa.root.offsetWidth;                       // makes the browser apply the old positions first
    ids.forEach(function (t) {
      var n = afterBy[t];
      movers[t].style.transition = reduce ? "none"
        : "left .9s cubic-bezier(.4,0,.2,1), top .9s cubic-bezier(.4,0,.2,1), width .9s cubic-bezier(.4,0,.2,1)";
      place(movers[t], n.resource, n.start, n.end);
    });
  }

  document.getElementById("replay").addEventListener("click", replay);
  setTimeout(replay, 500);                          // plays once when the page opens
})();