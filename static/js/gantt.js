(function () {
  var rows = JSON.parse(document.getElementById("gantt-data").textContent);
  var ids = JSON.parse(document.getElementById("resource-ids").textContent);
  var horizon = JSON.parse(document.getElementById("gantt-horizon").textContent);

  // One horizontal bar per task: x = how long it runs, base = when it starts, y = which resource.
  var traces = rows.map(function (r) {
    return {
      type: "bar", orientation: "h",
      x: [r.duration], y: [r.resource], base: [r.start],
      text: [r.task], textposition: "inside", insidetextanchor: "middle",
      marker: { color: "#38BDF8", opacity: 0.9, line: { color: "#0B0F14", width: 1 } },
      textfont: { color: "#0B0F14", size: 12 },
      hovertemplate: "<b>" + r.task + "</b> " + r.name + "<br>Start " + r.start + " h, ends " +
        (r.start + r.duration) + " h<br>Deadline " + r.deadline + " h<extra></extra>",
      showlegend: false
    };
  });

  var layout = {
    barmode: "overlay",
    height: 70 + ids.length * 52,
    margin: { l: 44, r: 16, t: 8, b: 40 },
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { color: "#8B98A9", family: "Inter, sans-serif", size: 12 },
    xaxis: { range: [0, horizon], dtick: 1, gridcolor: "#243040", zeroline: false, title: { text: "Hours" } },
    yaxis: { categoryorder: "array", categoryarray: ids, autorange: "reversed", gridcolor: "#243040" },
    bargap: 0.35
  };

  Plotly.newPlot("gantt", traces, layout, { displayModeBar: false, responsive: true });
})();