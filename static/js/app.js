(function () {
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Live UTC clock in the top bar
  var clock = document.getElementById("utc-clock");
  if (clock) {
    var months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
    var p = function (n) { return String(n).padStart(2, "0"); };
    var tick = function () {
      var d = new Date();
      clock.textContent = p(d.getUTCDate()) + " " + months[d.getUTCMonth()] + " " + d.getUTCFullYear() + "  " +
        p(d.getUTCHours()) + ":" + p(d.getUTCMinutes()) + ":" + p(d.getUTCSeconds()) + " UTC";
    };
    tick();
    setInterval(tick, 1000);
  }

  // Numbers count up from 0 when the page loads
  document.querySelectorAll("[data-count]").forEach(function (el) {
    var target = parseFloat(el.dataset.count) || 0;
    if (reduce || target === 0) { el.textContent = Math.round(target); return; }
    var t0 = null, dur = 700;
    var step = function (ts) {
      if (t0 === null) t0 = ts;
      var k = Math.min((ts - t0) / dur, 1);
      el.textContent = Math.round(target * (1 - Math.pow(1 - k, 3)));
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
})();