// Article editor: a small formatting toolbar for the body_html textarea, and the
// "import from document" button. No user-facing text lives here: every text is read
// from data-* attributes or the #error-texts list rendered by the template.
(function () {
  "use strict";

  function wrapSelection(area, open, close) {
    var start = area.selectionStart;
    var end = area.selectionEnd;
    var selected = area.value.slice(start, end);
    var replacement = open + selected + close;
    area.setRangeText(replacement, start, end, "select");
    area.focus();
  }

  function listFrom(text) {
    var lines = text.split(/\r?\n/).filter(function (line) { return line.trim() !== ""; });
    if (lines.length === 0) { lines = [""]; }
    return "<ul>\n" + lines.map(function (line) { return "  <li>" + line.trim() + "</li>"; }).join("\n") + "\n</ul>";
  }

  function safeHref(value) {
    var url = (value || "").trim();
    if (!/^(https?:\/\/|mailto:|\/)/i.test(url)) { return null; }
    return url.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function setUpToolbar(toolbar) {
    var area = document.getElementById(toolbar.dataset.target);
    if (!area) { return; }
    toolbar.addEventListener("click", function (event) {
      var button = event.target.closest("button[data-wrap]");
      if (!button) { return; }
      var tag = button.dataset.wrap;
      if (tag === "ul") {
        var start = area.selectionStart;
        var end = area.selectionEnd;
        area.setRangeText(listFrom(area.value.slice(start, end)), start, end, "select");
        area.focus();
        return;
      }
      if (tag === "a") {
        var href = safeHref(window.prompt(button.dataset.prompt || "", "https://"));
        if (href) { wrapSelection(area, '<a href="' + href + '">', "</a>"); }
        return;
      }
      wrapSelection(area, "<" + tag + ">", "</" + tag + ">");
    });
  }

  function errorText(code) {
    var list = document.getElementById("error-texts");
    if (!list) { return code; }
    var item = list.querySelector('li[data-code="' + (code || "").replace(/[^a-z0-9_]/g, "") + '"]')
      || list.querySelector('li[data-code=""]');
    return item ? item.textContent : code;
  }

  function setUpImport(button) {
    var input = document.getElementById("import-file");
    var status = document.getElementById("import-status");
    var title = document.getElementById("field-title");
    var body = document.getElementById("field-body");
    var token = document.querySelector('meta[name="csrf-token"]');
    if (!input || !status || !title || !body || !token) { return; }
    button.addEventListener("click", function () {
      if (!input.files || input.files.length === 0) {
        status.textContent = button.dataset.empty || "";
        return;
      }
      var data = new FormData();
      data.append("file", input.files[0]);
      button.disabled = true;
      status.textContent = button.dataset.busy || "";
      fetch(button.dataset.url, {
        method: "POST",
        body: data,
        credentials: "same-origin",
        headers: { "X-CSRFToken": token.content, "Accept": "application/json" }
      })
        .then(function (response) {
          return response.json().catch(function () { return { code: "http_error" }; })
            .then(function (json) { return { ok: response.ok, json: json }; });
        })
        .then(function (result) {
          if (!result.ok) {
            status.textContent = errorText(result.json.code);
            return;
          }
          if (!title.value.trim() && result.json.title) { title.value = result.json.title; }
          body.value = result.json.html || "";
          status.textContent = button.dataset.done || "";
        })
        .catch(function () { status.textContent = errorText("backend_unreachable"); })
        .finally(function () { button.disabled = false; });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".md-toolbar[data-target]").forEach(setUpToolbar);
    var importButton = document.getElementById("import-button");
    if (importButton) { setUpImport(importButton); }
  });
})();
