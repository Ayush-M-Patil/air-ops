// Draws the bases on a map. The colour is the worst weather expected in the next 12 hours.
(function () {
  ["mission-select", "sim-select"].forEach(function (id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener("change", function () { el.form.submit(); });
  });

  var box = document.getElementById("wx-map");
  var raw = document.getElementById("weather-data");
  if (!box || !raw) return;
  if (typeof L === "undefined") {
    box.innerHTML = '<p class="muted">The map library could not load (are you offline?). The table below still works.</p>';
    return;
  }
  var D = JSON.parse(raw.textContent);
  var map = L.map(box, { scrollWheelZoom: false });
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 12, attribution: "&copy; OpenStreetMap contributors"
  }).addTo(map);

  var colors = { low: "#34D399", medium: "#FBBF24", high: "#F87171" };
  var points = [];
  D.bases.forEach(function (b) {
    var c = colors[b.level] || colors.low;
    var m = L.circleMarker([b.lat, b.lon], { radius: 14, color: c, weight: 2, fillColor: c, fillOpacity: 0.35 }).addTo(map);
    var pop = document.createElement("div");                      // built with text only, so nothing can inject HTML
    var title = document.createElement("b"); title.textContent = b.name; pop.appendChild(title);
    var line = document.createElement("div");
    line.textContent = "Risk: " + b.level.toUpperCase() + (b.reasons.length ? " (" + b.reasons.join(", ") + ")" : " (calm)");
    pop.appendChild(line);
    m.bindPopup(pop);
    m.bindTooltip(b.name, { permanent: true, direction: "right", offset: [14, 0], className: "wx-label" });
    points.push([b.lat, b.lon]);
  });
  if (points.length) map.fitBounds(points, { padding: [60, 60], maxZoom: 7 });
  else map.setView([20.5, 78.9], 5);
})();