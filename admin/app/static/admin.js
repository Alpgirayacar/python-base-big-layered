// Panel-wide behaviour without inline scripts (the CSP forbids them):
// forms with a data-confirm attribute ask before they are sent.
(function () {
  "use strict";
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form instanceof HTMLFormElement && form.dataset.confirm) {
      if (!window.confirm(form.dataset.confirm)) { event.preventDefault(); }
    }
  });
})();
