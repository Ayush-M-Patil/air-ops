// Signs the user out after a period of inactivity, with a warning and a "Stay signed in" button.
// The server enforces the same limit (SESSION_COOKIE_AGE), so this is only the visible part.
(function () {
  var cfg = document.getElementById("idle-config");
  if (!cfg) return;
  var limit = parseInt(cfg.dataset.seconds, 10);
  if (!limit) return;

  var warnAt = Math.min(60, Math.floor(limit / 3));       // show the warning this many seconds before the end
  var left = limit;
  var box = document.getElementById("idle-warning");
  var count = document.getElementById("idle-count");

  var timer = setInterval(function () {
    left -= 1;
    if (left <= warnAt && left > 0) { box.hidden = false; count.textContent = left; }
    if (left <= -3) { clearInterval(timer); window.location.href = cfg.dataset.url; }   // 3 s after the server limit
  }, 1000);

  document.getElementById("idle-stay").addEventListener("click", function () {
    fetch(cfg.dataset.keepalive, { credentials: "same-origin" })
      .then(function (r) {
        if (r.status === 204) { left = limit; box.hidden = true; }      // server accepted: timer restarts
        else { window.location.href = cfg.dataset.url; }                 // session was already gone
      })
      .catch(function () { window.location.href = cfg.dataset.url; });
  });
})();