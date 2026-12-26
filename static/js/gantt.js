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
      marker: { color: "#A31C1B", opacity: 0.92, line: { color: "#EDEBE6", width: 1 } },
      textfont: { color: "#EDEBE6", size: 12 },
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
    font: { color: "#A6AAA2", family: "Inter, sans-serif", size: 12 },
    xaxis: { range: [0, horizon], dtick: 1, gridcolor: "rgba(237,235,230,.12)", zeroline: false, title: { text: "Hours" } },
    yaxis: { categoryorder: "array", categoryarray: ids, autorange: "reversed", gridcolor: "rgba(237,235,230,.12)" },
    bargap: 0.35
  };

  Plotly.newPlot("gantt", traces, layout, { displayModeBar: false, responsive: true });
})();