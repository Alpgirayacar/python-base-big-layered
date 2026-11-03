// Click counts: any element with data-click="<name>" reports {kind:"click", name} to the beacon
// URL in <body data-beacon>. The server ignores names outside its allow-list. No cookies, no ids.
(function () {
  "use strict";
  var url = document.body && document.body.dataset.beacon;
  if (!url || !navigator.sendBeacon) {
    return;
  }
  function report(name) {
    var body = new Blob([JSON.stringify({ kind: "click", name: name })], {
      type: "application/json",
    });
    navigator.sendBeacon(url, body);
  }
  document.addEventListener("click", function (event) {
    var el = event.target instanceof Element ? event.target.closest("[data-click]") : null;
    if (el && el.tagName !== "AUDIO" && el.tagName !== "VIDEO") {
      report(el.getAttribute("data-click"));
    }
  });
  document.addEventListener(
    "play",
    function (event) {
      var el = event.target;
      if (el instanceof Element && el.hasAttribute("data-click")) {
        report(el.getAttribute("data-click"));
      }
    },
    true
  );
})();
