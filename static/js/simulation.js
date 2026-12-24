// The simulation clock. stateAt() works out what is happening at one moment; the rest only draws it.
(function () {
  var LEVEL_RANK = { low: 0, medium: 1, high: 2 };

  function hourIndex(model, t) {
    var n = model.bases.length && model.bases[0].hours.length ? model.bases[0].hours.length : 1;
    return Math.max(0, Math.min(Math.floor(t + 1e-9), n - 1));
  }

  // What is true at time t (in mission hours).
  function stateAt(model, t) {
    var down = function (res) { return model.outage && model.outage.resource === res && t >= model.outage.from && t < model.outage.to; };
    var tasks = model.tasks.map(function (k) {
      var status, progress = 0;
      if (k.blocked) status = t >= k.start ? "blocked" : "upcoming";
      else if (t >= k.end) status = "done";
      else if (t >= k.start) { status = "active"; progress = (t - k.start) / (k.end - k.start); }
      else status = "upcoming";
      return { task: k.task, name: k.name, resource: k.resource, start: k.start, end: k.end, base: k.base, status: status, progress: progress };
    });

    var fleet = model.resources.map(function (r) {
      var mine = tasks.filter(function (k) { return k.resource === r.id; });
      var active = mine.filter(function (k) { return k.status === "active"; })[0];
      var stuck = mine.filter(function (k) { return k.status === "blocked" && t >= k.start && t < k.end; })[0];
      var next = mine.filter(function (k) { return k.status === "upcoming"; })[0];
      var status, detail;
      if (down(r.id)) { status = "down"; detail = stuck ? stuck.task + " cannot fly" : "Out of service"; }
      else if (active) { status = "flying"; detail = active.task + ": " + active.name; }
      else if (next) { status = "idle"; detail = "Next: " + next.task + " at " + clock(next.start); }
      else if (mine.some(function (k) { return k.status === "blocked"; })) {
        status = "missed";
        detail = "Missed: " + mine.filter(function (k) { return k.status === "blocked"; }).map(function (k) { return k.task; }).join(", ");
      }
      else { status = "finished"; detail = "No more tasks"; }
      return { id: r.id, name: r.name, status: status, detail: detail, progress: active ? active.progress : 0 };
    });

    var idx = hourIndex(model, t);
    var bases = model.bases.map(function (b) {
      var h = b.hours[idx] || { level: "low", reasons: [] };
      return { id: b.id, name: b.name, level: h.level, reasons: h.reasons };
    });
    var level = {};
    bases.forEach(function (b) { level[b.id] = b; });

    var warnings = tasks.filter(function (k) { return k.status === "active" && k.base && level[k.base] && level[k.base].level !== "low"; })
      .map(function (k) { return { task: k.task, name: k.name, base: level[k.base].name, level: level[k.base].level, reasons: level[k.base].reasons }; });

    var count = function (s) { return tasks.filter(function (k) { return k.status === s; }).length; };
    return {
      tasks: tasks, fleet: fleet, bases: bases, warnings: warnings,
      counts: { done: count("done"), active: count("active"), blocked: count("blocked"), upcoming: count("upcoming") },
      hazards: bases.filter(function (b) { return b.level !== "low"; }).length,
      events: model.events.filter(function (e) { return e.t <= t + 1e-9; })
    };
  }

  function clock(t) {
    var m = Math.round(t * 60);
    return "T+" + String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
  }

  if (typeof module !== "undefined") module.exports = { stateAt: stateAt, clock: clock };
  if (typeof document === "undefined") return;

  // ------------------------------------------------------------------ the page
  ["mission-select", "sim-select", "plan-select", "fault-box"].forEach(function (id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener("change", function () { el.form.submit(); });
  });
  var raw = document.getElementById("sim-data");
  if (!raw) return;
  var M = JSON.parse(raw.textContent);
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var ROW = 46, BAR = 32, SECONDS_PER_HOUR = 5;
  var $ = function (id) { return document.getElementById(id); };
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function pct(h) { return (h / M.horizon * 100) + "%"; }

  // timeline, built once
  var lane = {}; M.resources.forEach(function (r, i) { lane[r.id] = i; });
  var root = $("sim-timeline"); root.style.height = (M.resources.length * ROW + 24) + "px";
  var area = el("div", "dg-area"); area.style.height = (M.resources.length * ROW) + "px"; root.appendChild(area);
  M.resources.forEach(function (r, i) {
    var lab = el("div", "dg-label", r.id); lab.style.top = (i * ROW + 2) + "px"; root.appendChild(lab);
    var ln = el("div", "dg-lane"); ln.style.top = (i * ROW + 2) + "px"; area.appendChild(ln);
  });
  for (var h = 0; h <= M.horizon; h += 2) {
    var g = el("div", "dg-grid"); g.style.left = pct(h); g.style.height = (M.resources.length * ROW) + "px"; area.appendChild(g);
    var tk = el("div", "dg-tick", String(h)); tk.style.left = pct(h); tk.style.top = (M.resources.length * ROW + 4) + "px"; area.appendChild(tk);
  }
  if (M.outage) {
    var o = el("div", "dg-bar out", "down"); o.style.left = pct(M.outage.from); o.style.width = pct(M.outage.to - M.outage.from);
    o.style.top = (lane[M.outage.resource] * ROW + (ROW - BAR) / 2) + "px"; area.appendChild(o);
  }
  var bars = {};
  M.tasks.forEach(function (k) {
    var b = el("div", "dg-bar", k.task);
    b.style.left = pct(k.start); b.style.width = pct(k.end - k.start); b.style.top = (lane[k.resource] * ROW + (ROW - BAR) / 2) + "px";
    b.title = k.task + " " + k.name; area.appendChild(b); bars[k.task] = b;
  });
  var nowLine = el("div", "sim-now"); nowLine.style.height = (M.resources.length * ROW) + "px"; area.appendChild(nowLine);

  // fleet board, built once
  var fleetEls = {};
  M.resources.forEach(function (r) {
    var card = el("div", "card fleet-card"); var head = el("div", "row-between");
    head.appendChild(el("b", "", r.id + " " + r.name)); var chip = el("span", "chip"); head.appendChild(chip);
    var detail = el("div", "muted small-text"); var bar = el("div", "bar"); var fill = document.createElement("i"); bar.appendChild(fill);
    card.appendChild(head); card.appendChild(detail); card.appendChild(bar); $("sim-fleet").appendChild(card);
    fleetEls[r.id] = { card: card, chip: chip, detail: detail, fill: fill };
  });

  var CHIP = { flying: ["ok", "FLYING"], idle: ["info", "IDLE"], down: ["bad", "DOWN"], missed: ["bad", "MISSED"], finished: ["", "DONE"] };
  var LEVEL_CHIP = { low: "ok", medium: "warn", high: "bad" };
  var shownEvents = -1;

  function draw(t) {
    var s = stateAt(M, t);
    $("sim-clock").textContent = clock(t);
    $("sim-slider").value = Math.round(t * 60);
    nowLine.style.left = pct(t);
    s.tasks.forEach(function (k) { bars[k.task].className = "dg-bar" + (k.status === "done" ? " sim-done" : k.status === "active" ? " sim-active" : k.status === "blocked" ? " sim-blocked" : ""); });
    s.fleet.forEach(function (f) {
      var e = fleetEls[f.id], c = CHIP[f.status];
      e.chip.className = "chip " + c[0]; e.chip.textContent = c[1]; e.detail.textContent = f.detail;
      e.fill.style.width = Math.round(f.progress * 100) + "%"; e.card.classList.toggle("fleet-down", f.status === "down" || f.status === "missed");
    });
    $("k-done").textContent = s.counts.done + " / " + M.tasks.length;
    $("k-active").textContent = s.counts.active; $("k-blocked").textContent = s.counts.blocked; $("k-haz").textContent = s.hazards;

    var chips = $("sim-bases"); chips.innerHTML = "";
    s.bases.forEach(function (b) {
      var c = el("span", "chip " + LEVEL_CHIP[b.level], b.name + ": " + b.level.toUpperCase());
      if (b.reasons.length) c.title = b.reasons.join(", "); chips.appendChild(c);
    });
    var w = $("sim-warnings"); w.innerHTML = "";
    s.warnings.forEach(function (x) {
      w.appendChild(el("div", "alert " + (x.level === "high" ? "error" : "info"),
        x.task + " is flying to " + x.base + " in " + x.level.toUpperCase() + " weather (" + x.reasons.join(", ") + ")"));
    });
    if (s.counts.blocked) w.appendChild(el("div", "alert error", s.counts.blocked + " task(s) cannot fly because their aircraft is down. A re-plan is needed."));

    if (s.events.length !== shownEvents) {
      shownEvents = s.events.length; var ul = $("sim-events"); ul.innerHTML = "";
      s.events.slice().reverse().slice(0, 14).forEach(function (ev) {
        var li = el("li", "ev ev-" + ev.kind); li.appendChild(el("span", "mono", clock(ev.t))); li.appendChild(el("span", "", ev.text)); ul.appendChild(li);
      });
      if (!s.events.length) ul.appendChild(el("li", "muted", "Press Play to start the day."));
    }
  }

  // controls
  var t = 0, speed = 1, timer = null;
  var slider = $("sim-slider"); slider.max = Math.round(M.horizon * 60);
  function setPlaying(on) {
    $("sim-play").innerHTML = on ? '<i class="ti ti-player-pause"></i> Pause' : '<i class="ti ti-player-play"></i> Play';
    if (timer) { clearInterval(timer); timer = null; }
    if (on) timer = setInterval(function () {
      t = Math.min(M.horizon, t + 0.1 * speed / SECONDS_PER_HOUR); draw(t);
      if (t >= M.horizon) setPlaying(false);
    }, 100);
  }
  $("sim-play").addEventListener("click", function () { if (!timer && t >= M.horizon) t = 0; setPlaying(!timer); });
  $("sim-reset").addEventListener("click", function () { setPlaying(false); t = 0; draw(t); });
  slider.addEventListener("input", function () { t = slider.value / 60; draw(t); });
  Array.prototype.forEach.call(document.querySelectorAll("[data-speed]"), function (b) {
    b.addEventListener("click", function () {
      speed = parseFloat(b.dataset.speed);
      Array.prototype.forEach.call(document.querySelectorAll("[data-speed]"), function (x) { x.classList.toggle("on", x === b); });
    });
  });
  draw(0);
})();