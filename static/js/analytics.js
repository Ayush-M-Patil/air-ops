// Draws the analytics charts from the numbers the page sends, using the same dark colours as the site.
(function () {
  var D = JSON.parse(document.getElementById("analytics-data").textContent);

  var sel = document.getElementById("mission-select");
  if (sel) sel.addEventListener("change", function () { sel.form.submit(); });

  if (typeof Plotly === "undefined") return;
  var cfg = { displayModeBar: false, responsive: true };
  var base = {
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { color: "#A6AAA2", family: "Inter, sans-serif", size: 12 },
    margin: { l: 50, r: 20, t: 20, b: 50 }, height: 300
  };
  function merge(extra) { var o = {}, k; for (k in base) o[k] = base[k]; for (k in extra) o[k] = extra[k]; return o; }
  function empty(id, text) { var el = document.getElementById(id); if (el) el.innerHTML = '<p class="muted">' + text + '</p>'; }

  // 1. Plans by status (donut)
  var P = D.plans, names = { pending: "Waiting", approved: "Approved", rejected: "Rejected", superseded: "Replaced" };
  var colors = { pending: "#C09A55", approved: "#82A88A", rejected: "#A31C1B", superseded: "#455249" };
  var keys = Object.keys(P).filter(function (k) { return P[k] > 0; });
  if (!keys.length) { empty("chart-plans", "No plans yet. They appear once a planner submits one."); }
  else {
    Plotly.newPlot("chart-plans", [{
      type: "pie", hole: 0.6, labels: keys.map(function (k) { return names[k]; }),
      values: keys.map(function (k) { return P[k]; }), marker: { colors: keys.map(function (k) { return colors[k]; }) },
      textinfo: "label+value", sort: false
    }], merge({ showlegend: false, margin: { l: 10, r: 10, t: 10, b: 10 } }), cfg);
  }

  // 2. Activity over the last 7 days (stacked bars)
  if (D.activity && document.getElementById("chart-activity")) {
    var ac = { signins: "#82A88A", failed: "#A31C1B", denied: "#C09A55", plans: "#667F68", other: "#455249" };
    Plotly.newPlot("chart-activity", D.activity.series.map(function (s) {
      return { type: "bar", name: s.label, x: D.activity.days, y: s.values, marker: { color: ac[s.key] } };
    }), merge({ barmode: "stack", legend: { orientation: "h", y: 1.2 },
      xaxis: { gridcolor: "#243040" }, yaxis: { gridcolor: "#243040", title: { text: "Events" } } }), cfg);
  }

  // 3. Fleet utilisation
  if (!D.util.length) { empty("chart-util", "No mission available at your clearance."); }
  else {
    Plotly.newPlot("chart-util", [{
      type: "bar", x: D.util.map(function (u) { return u.resource + " " + u.name; }),
      y: D.util.map(function (u) { return u.percent; }),
      text: D.util.map(function (u) { return u.percent + "%"; }), textposition: "outside",
      marker: { color: "#667F68" }
    }], merge({ xaxis: { gridcolor: "rgba(237,235,230,.12)" },
      yaxis: { range: [0, 100], gridcolor: "rgba(237,235,230,.12)", title: { text: "Busy (%)" } } }), cfg);
  }

  // 4. Strategy benchmark: bars = tasks moved, line = total delay (hours)
  if (!D.bench) { empty("chart-bench", "No sample results for this mission yet."); }
  else {
    var x = D.bench.rows.map(function (r) { return r.label; });
    Plotly.newPlot("chart-bench", [
      { type: "bar", name: "Tasks moved", x: x, y: D.bench.rows.map(function (r) { return r.moved; }), marker: { color: "#667F68" } },
      { type: "scatter", mode: "lines+markers", name: "Total delay (h)", x: x, yaxis: "y2",
        y: D.bench.rows.map(function (r) { return r.delay; }), line: { color: "#C09A55", width: 3 }, marker: { size: 9 } }
    ], merge({ legend: { orientation: "h", y: 1.2 }, xaxis: { gridcolor: "rgba(237,235,230,.12)", tickangle: -20 },
      yaxis: { title: { text: "Tasks moved" }, gridcolor: "rgba(237,235,230,.12)", rangemode: "tozero", dtick: 2 },
      yaxis2: { title: { text: "Delay (h)" }, overlaying: "y", side: "right", rangemode: "tozero", showgrid: false },
      margin: { l: 50, r: 55, t: 20, b: 80 } }), cfg);
  }
})();