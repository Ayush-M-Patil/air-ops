// The slider (applies on release) and the trade-off chart.
(function () {
  // ---- slider: show the number while dragging, reload the page when released ----
  var slider = document.getElementById("weight");
  var out = document.getElementById("wval");
  if (slider) {
    slider.addEventListener("input", function () { out.textContent = slider.value; });
    slider.addEventListener("change", function () { document.getElementById("studio").submit(); });
  }

  // ---- chart: bars = tasks moved, line = total delay ----
  var T = JSON.parse(document.getElementById("tradeoff-data").textContent);
  var box = document.getElementById("tradeoff");
  if (!T.rows.length || typeof Plotly === "undefined") { box.textContent = "No data for this chart yet."; return; }

  var x = T.rows.map(function (r) { return r.weight; });
  var moved = {
    x: x, y: T.rows.map(function (r) { return r.moved; }), type: "bar", name: "Tasks moved", width: 16,
    marker: { color: T.rows.map(function (r) { return r.weight === T.current ? "#A31C1B" : "#667F68"; }) }
  };
  var delay = {
    x: x, y: T.rows.map(function (r) { return r.delay; }), type: "scatter", mode: "lines+markers",
    name: "Total delay (h)", yaxis: "y2", line: { color: "#C09A55", width: 3 }, marker: { size: 9 }
  };
  var layout = {
    height: 320, margin: { l: 50, r: 55, t: 30, b: 60 },
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { color: "#A6AAA2", family: "Inter, sans-serif", size: 12 },
    legend: { orientation: "h", y: 1.18 },
    xaxis: { title: { text: "Stability weight (0 = ignore changes, 100 = keep the plan)" }, tickvals: x, gridcolor: "rgba(237,235,230,.12)" },
    yaxis: { title: { text: "Tasks moved" }, gridcolor: "rgba(237,235,230,.12)", rangemode: "tozero", dtick: 2 },
    yaxis2: { title: { text: "Delay (h)" }, overlaying: "y", side: "right", rangemode: "tozero", showgrid: false }
  };
  Plotly.newPlot("tradeoff", [moved, delay], layout, { displayModeBar: false, responsive: true });
})();