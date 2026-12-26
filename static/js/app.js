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

  var shell = document.querySelector(".shell");
  var sidebarToggle = document.getElementById("sidebar-toggle");
  if (shell && sidebarToggle) {
    var mobileNavigation = window.matchMedia("(max-width: 860px)");
    var syncNavigationState = function () {
      var expanded = mobileNavigation.matches
        ? shell.classList.contains("nav-open")
        : !shell.classList.contains("sidebar-collapsed");
      sidebarToggle.setAttribute("aria-expanded", String(expanded));
      sidebarToggle.setAttribute("aria-label", expanded ? "Collapse navigation" : "Expand navigation");
    };

    sidebarToggle.addEventListener("click", function () {
      if (mobileNavigation.matches) {
        shell.classList.toggle("nav-open");
      } else {
        shell.classList.toggle("sidebar-collapsed");
      }
      syncNavigationState();
    });

    document.querySelectorAll(".nav-item").forEach(function (item) {
      item.addEventListener("click", function () {
        if (mobileNavigation.matches) {
          shell.classList.remove("nav-open");
          syncNavigationState();
        }
      });
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && mobileNavigation.matches && shell.classList.contains("nav-open")) {
        shell.classList.remove("nav-open");
        syncNavigationState();
        sidebarToggle.focus();
      }
    });

    if (mobileNavigation.addEventListener) {
      mobileNavigation.addEventListener("change", function () {
        shell.classList.remove("nav-open");
        syncNavigationState();
      });
    } else if (mobileNavigation.addListener) {
      mobileNavigation.addListener(function () {
        shell.classList.remove("nav-open");
        syncNavigationState();
      });
    }

    syncNavigationState();
  }
})();