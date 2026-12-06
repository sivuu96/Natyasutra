// Filter bars (form.filters with method="get") apply as you choose: a list, a tick box or a date
// applies at once, and a search box applies when you stop typing or press Enter. The Show button is
// hidden, and "Clear filters" appears when any filter is set. Without JavaScript the form still works
// with its button, as before.
(function () {
  "use strict";
  var KEY = "natya-filter-focus";

  function submit(form) {
    var active = document.activeElement;
    if (active && active.form === form && active.name && typeof active.selectionStart === "number") {
      sessionStorage.setItem(KEY, JSON.stringify(
        {path: location.pathname, name: active.name, caret: active.selectionStart}));
    }
    if (form.requestSubmit) { form.requestSubmit(); } else { form.submit(); }
  }

  // After a search box applied itself, put the cursor back where it was, so typing can go on.
  function restoreFocus() {
    var saved;
    try { saved = JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch (e) { saved = null; }
    sessionStorage.removeItem(KEY);
    if (!saved || saved.path !== location.pathname) { return; }
    var field = document.querySelector('form.filters[method="get"] [name="' + saved.name + '"]');
    if (field) {
      field.focus();
      var at = Math.min(saved.caret, field.value.length);
      try { field.setSelectionRange(at, at); } catch (e) { /* some inputs have no caret */ }
    }
  }

  function clearLink(form) {
    var hidden = {};
    var keep = new URLSearchParams();
    form.querySelectorAll('input[type="hidden"]').forEach(function (input) {
      hidden[input.name] = true;
      if (input.value && input.name !== "csrf_token") { keep.append(input.name, input.value); }
    });
    var set = false;
    new URLSearchParams(location.search).forEach(function (value, name) {
      if (value && name !== "p" && !hidden[name]) { set = true; }
    });
    if (!set) { return; }
    var target = new URL(form.getAttribute("action") || location.pathname, location.href);
    target.search = keep.toString();
    var link = document.createElement("a");
    link.className = "btn clear-filters";
    link.href = target.pathname + (target.search || "");
    link.textContent = "Clear filters";
    form.appendChild(link);
  }

  document.querySelectorAll('form.filters[method="get"]').forEach(function (form) {
    var timer = null;
    form.querySelectorAll('button[type="submit"], button:not([type])').forEach(function (button) {
      button.hidden = true;
    });
    form.addEventListener("change", function (event) {
      if (event.target.matches('select, input[type="checkbox"], input[type="radio"], input[type="date"], ' +
                               'input[type="month"], input[type="datetime-local"]')) {
        submit(form);
      }
    });
    form.addEventListener("input", function (event) {
      if (!event.target.matches('input[type="search"], input[type="text"], input:not([type])')) { return; }
      clearTimeout(timer);
      timer = setTimeout(function () { submit(form); }, 600);
    });
    form.addEventListener("submit", function () { clearTimeout(timer); });
    clearLink(form);
  });
  restoreFocus();
})();
