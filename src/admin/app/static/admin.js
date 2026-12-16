// Keep what was typed (review, 2026-12-16). When a form is sent, what is in it is kept in this browser
// tab for half an hour. If the page that comes back says the save didn't happen (a red message, or
// "now do that again" after confirming it's you), the same form is filled in again, so only the mistake
// needs fixing. When the save went through, it is forgotten. Never kept: bank account numbers and
// anything else marked data-no-keep, sign-in codes, passwords, files and the page's hidden values.
// It runs first, so the text editors and the boxes that show or hide set themselves up from it.
(function () {
  "use strict";
  var PREFIX = "natya-typed:", HALF_HOUR = 30 * 60 * 1000;
  var retry = document.querySelector("main[data-retry]") !== null;
  var keepable = function (el) {
    return el.name && el.name !== "csrf_token" && !el.disabled && !el.hasAttribute("data-no-keep") &&
      !el.closest("[data-no-keep]") && el.autocomplete !== "one-time-code" &&
      !/^(hidden|password|file|submit|button|reset|image)$/.test(el.type);
  };
  var keyOf = function (form) {
    var action = new URL(form.getAttribute("action") || location.href, location.href).pathname;
    var same = Array.prototype.filter.call(document.querySelectorAll("form"), function (f) {
      return new URL(f.getAttribute("action") || location.href, location.href).pathname === action;
    });
    return PREFIX + action + "#" + same.indexOf(form);
  };
  var forms = Array.prototype.filter.call(document.querySelectorAll("form"), function (form) {
    return (form.getAttribute("method") || "").toLowerCase() === "post" && !form.hasAttribute("data-no-keep");
  });
  // forget anything older than half an hour, wherever it was typed
  Object.keys(sessionStorage).forEach(function (key) {
    if (key.indexOf(PREFIX) !== 0) { return; }
    try {
      if (Date.now() - JSON.parse(sessionStorage.getItem(key)).at > HALF_HOUR) { sessionStorage.removeItem(key); }
    } catch (e) { sessionStorage.removeItem(key); }
  });
  forms.forEach(function (form) {
    var key = keyOf(form), kept = null;
    try { kept = JSON.parse(sessionStorage.getItem(key)); } catch (e) { kept = null; }
    if (!kept) { return; }
    sessionStorage.removeItem(key);  // used once, or forgotten when the save went through
    if (!retry) { return; }
    var seen = {};  // boxes sharing a name (a row of amounts, say) are filled in order
    Array.prototype.forEach.call(form.elements, function (el) {
      if (!keepable(el) || !Object.prototype.hasOwnProperty.call(kept.fields, el.name)) { return; }
      var values = kept.fields[el.name];
      if (el.type === "checkbox" || el.type === "radio") {
        el.checked = values.indexOf(el.value) !== -1;
      } else if (el.tagName === "SELECT" && el.multiple) {
        Array.prototype.forEach.call(el.options, function (o) { o.selected = values.indexOf(o.value) !== -1; });
      } else {
        var at = seen[el.name] = (seen[el.name] === undefined ? 0 : seen[el.name] + 1);
        if (values[at] !== undefined) { el.value = values[at]; }
      }
    });
  });
  // read when the form is sent, after the page's other scripts (the text editors copy their text in)
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || forms.indexOf(form) === -1) { return; }  // e.g. "Are you sure?" said no
    var key = keyOf(form), fields = {};
    Array.prototype.forEach.call(form.elements, function (el) {
      if (!keepable(el)) { return; }
      fields[el.name] = fields[el.name] || [];
      if (el.type === "checkbox" || el.type === "radio") {
        if (el.checked) { fields[el.name].push(el.value); }
      } else if (el.tagName === "SELECT" && el.multiple) {
        Array.prototype.forEach.call(el.selectedOptions, function (o) { fields[el.name].push(o.value); });
      } else {
        fields[el.name].push(el.value);
      }
    });
    try { sessionStorage.setItem(key, JSON.stringify({at: Date.now(), fields: fields})); } catch (e) { /* full */ }
  });
})();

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
    // Date boxes: typing a date fires a change on every digit of the year (0002, 0020, 0202, 2021), so
    // these wait until the typing stops and the date is a whole one, or until the box is left.
    var dated = 'input[type="date"], input[type="month"], input[type="datetime-local"]';
    var whole = function (box) { return box.value === "" || Number(box.value.slice(0, 4)) >= 1900; };
    var changed = function (box) { return box.value !== box.defaultValue; };
    var later = function (box, wait) {
      clearTimeout(timer);
      timer = setTimeout(function () {
        var bad = Array.prototype.some.call(form.querySelectorAll(dated), function (other) {
          return !other.checkValidity() || !whole(other);
        });
        if (!bad && changed(box)) { submit(form); }
      }, wait);
    };
    form.addEventListener("change", function (event) {
      if (event.target.matches(dated)) {
        later(event.target, 900);
      } else if (event.target.matches('select, input[type="checkbox"], input[type="radio"]')) {
        submit(form);
      }
    });
    form.addEventListener("focusout", function (event) {
      if (event.target.matches(dated)) { later(event.target, 0); }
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

// Rich text (textarea[data-rich]): a box with a small toolbar, for headings, bold, italic, links and lists
// (app/richtext.py). What is typed is copied into the hidden textarea, so the form posts it as before.
// Pasted text keeps only the same formatting; the server cleans everything again when it is saved.
// Without JavaScript the textarea shows, holding the text with its tags.
(function () {
  "use strict";
  var KEEP = {P: 1, H2: 1, H3: 1, BR: 1, STRONG: 1, EM: 1, A: 1, UL: 1, OL: 1, LI: 1};
  var RENAME = {B: "STRONG", I: "EM", DIV: "P", H1: "H2", H4: "H3", H5: "H3", H6: "H3",
                BLOCKQUOTE: "P", PRE: "P", SECTION: "P", ARTICLE: "P", TR: "P"};
  var DROP = {SCRIPT: 1, STYLE: 1, IFRAME: 1, OBJECT: 1, EMBED: 1, HEAD: 1, TITLE: 1, TEMPLATE: 1, NOSCRIPT: 1,
              SVG: 1, MATH: 1, IMG: 1, VIDEO: 1, AUDIO: 1, CANVAS: 1, FORM: 1, INPUT: 1, BUTTON: 1, SELECT: 1,
              TEXTAREA: 1, META: 1, LINK: 1};
  var LINK = /^(https?:\/\/\S+|mailto:\S+|\/(?![\/\\])\S*)$/i;  // not //host or /\host: another site

  function cleanInto(source, target) {
    Array.prototype.forEach.call(source.childNodes, function (node) {
      if (node.nodeType === 3) { target.appendChild(document.createTextNode(node.nodeValue)); return; }
      if (node.nodeType !== 1) { return; }
      var tag = RENAME[node.tagName] || node.tagName;
      if (DROP[tag]) { return; }
      if (tag === "TD" || tag === "TH") { target.appendChild(document.createTextNode(" ")); }
      if (!KEEP[tag] || (tag === "A" && !LINK.test(node.getAttribute("href") || ""))) {
        cleanInto(node, target);
        return;
      }
      var copy = document.createElement(tag);
      if (tag === "A") { copy.setAttribute("href", node.getAttribute("href")); }
      cleanInto(node, copy);
      target.appendChild(copy);
    });
    return target;
  }

  function escapeHtml(text) {
    return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function isEmpty(editor) { return !editor.textContent.replace(/\s| /g, ""); }

  var BUTTONS = [
    {command: "formatBlock", value: "h2", label: "Heading", title: "Make this line a heading"},
    {command: "formatBlock", value: "h3", label: "Sub-heading", title: "Make this line a smaller heading"},
    {command: "formatBlock", value: "p", label: "Text", title: "Make this line ordinary text"},
    {command: "bold", label: "B", title: "Bold (Ctrl+B)", style: "font-weight:700"},
    {command: "italic", label: "I", title: "Italic (Ctrl+I)", style: "font-style:italic"},
    {command: "link", label: "Link", title: "Make the selected words a link (Ctrl+K)"},
    {command: "unlink", label: "No link", title: "Take the link off the selected words"},
    {command: "insertUnorderedList", label: "• List", title: "Bulleted list"},
    {command: "insertOrderedList", label: "1. List", title: "Numbered list"}
  ];

  function addLink(editor) {
    var selection = window.getSelection();
    var range = selection.rangeCount ? selection.getRangeAt(0) : null;
    var url = window.prompt("Link address: a web address (https://…), an email (mailto:…) or a page of the site (/…)", "https://");
    if (!url || url === "https://") { return; }
    url = url.trim();
    if (!LINK.test(url)) {
      window.alert("That is not a link that can be used. It must start with https://, http://, mailto: or /.");
      return;
    }
    editor.focus();
    if (range) { selection.removeAllRanges(); selection.addRange(range); }
    if (range && !range.collapsed) {
      document.execCommand("createLink", false, url);
    } else {
      document.execCommand("insertHTML", false, '<a href="' + escapeHtml(url) + '">' + escapeHtml(url) + "</a>");
    }
  }

  function setup(area) {
    var box = document.createElement("div");
    box.className = "rich";
    var bar = document.createElement("div");
    bar.className = "rich-bar";
    bar.setAttribute("role", "toolbar");
    var editor = document.createElement("div");
    editor.className = "rich-text";
    editor.contentEditable = "true";
    editor.setAttribute("role", "textbox");
    editor.setAttribute("aria-multiline", "true");
    var label = area.id && document.querySelector('label[for="' + area.id + '"]');
    if (label) {
      if (!label.id) { label.id = area.id + "-label"; }
      editor.setAttribute("aria-labelledby", label.id);
      label.addEventListener("click", function () { editor.focus(); });
    }
    editor.style.minHeight = Math.max(4, parseInt(area.getAttribute("rows") || "5", 10)) * 1.6 + "em";
    // what it starts with is cleaned too (parsed inertly, so nothing in it can run)
    cleanInto(new DOMParser().parseFromString(area.value, "text/html").body, editor);
    if (isEmpty(editor)) { editor.innerHTML = "<p><br></p>"; }

    var pressed = [];
    BUTTONS.forEach(function (b) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "rich-btn";
      button.textContent = b.label;
      button.title = b.title;
      button.setAttribute("aria-label", b.title);
      if (b.style) { button.setAttribute("style", b.style); }
      button.addEventListener("mousedown", function (event) { event.preventDefault(); });  // keep the selection
      button.addEventListener("click", function () {
        editor.focus();
        if (b.command === "link") { addLink(editor); } else { document.execCommand(b.command, false, b.value || null); }
        sync();
      });
      if (b.command !== "link" && b.command !== "unlink" && b.command !== "formatBlock") {
        button.setAttribute("aria-pressed", "false");
        pressed.push([b.command, button]);
      }
      bar.appendChild(button);
    });

    function sync() { area.value = isEmpty(editor) ? "" : editor.innerHTML; }
    function showState() {
      if (document.activeElement !== editor) { return; }
      pressed.forEach(function (p) {
        var on = false;
        try { on = document.queryCommandState(p[0]); } catch (e) { on = false; }
        p[1].setAttribute("aria-pressed", on ? "true" : "false");
      });
    }

    editor.addEventListener("focus", function () {
      try { document.execCommand("defaultParagraphSeparator", false, "p"); } catch (e) { /* older browsers */ }
    });
    editor.addEventListener("input", sync);
    editor.addEventListener("keyup", showState);
    editor.addEventListener("mouseup", showState);
    editor.addEventListener("keydown", function (event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        addLink(editor);
        sync();
      }
    });
    editor.addEventListener("paste", function (event) {
      var data = event.clipboardData;
      if (!data) { return; }
      event.preventDefault();
      var pastedHtml = data.getData("text/html");
      var html;
      if (pastedHtml) {
        var doc = new DOMParser().parseFromString(pastedHtml, "text/html");
        html = cleanInto(doc.body, document.createElement("div")).innerHTML;
      } else {
        html = data.getData("text/plain").split(/\r?\n\s*\r?\n/).map(function (para) {
          return "<p>" + escapeHtml(para.trim()).replace(/\r?\n/g, "<br>") + "</p>";
        }).join("");
      }
      document.execCommand("insertHTML", false, html);
      sync();
    });

    var required = area.hasAttribute("required");
    area.removeAttribute("required");
    area.removeAttribute("maxlength");
    area.hidden = true;
    box.appendChild(bar);
    box.appendChild(editor);
    area.parentNode.insertBefore(box, area.nextSibling);
    if (area.form) {
      area.form.addEventListener("submit", function (event) {
        sync();
        if (required && isEmpty(editor)) {
          event.preventDefault();
          box.classList.add("rich-missing");
          editor.focus();
        }
      });
    }
    editor.addEventListener("input", function () { box.classList.remove("rich-missing"); });
  }

  document.querySelectorAll("textarea[data-rich]").forEach(setup);
})();

// The sidebar's groups (2026-12-07): Dance, Music and Gallery are always open; another group opens
// when you are in it, and stays as you left it (opened or shut) from page to page.
(function () {
  "use strict";
  var KEY = "natya-nav-open";
  var boxes = document.querySelectorAll(".sidebar details.nav-group-box");
  if (!boxes.length) { return; }
  var opened = {};
  try { opened = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { opened = {}; }
  Array.prototype.forEach.call(boxes, function (box) {
    var name = box.getAttribute("data-group");
    if (box.hasAttribute("data-main")) {
      box.querySelector("summary").addEventListener("click", function (e) { e.preventDefault(); });
      return;
    }
    if (!box.hasAttribute("data-here") && opened[name]) { box.open = true; }
    box.addEventListener("toggle", function () {
      opened[name] = box.open;
      try { localStorage.setItem(KEY, JSON.stringify(opened)); } catch (e) { /* private mode */ }
    });
  });
})();

// The sidebar keeps its place (2026-12-10): it scrolls on its own, so going to another page put it
// back at the top. Where it was is saved as you leave a page and put back on the next one (after the
// groups above have opened, so the heights match). With nothing saved, the current page's link is
// brought into view.
(function () {
  "use strict";
  var KEY = "natya-nav-scroll";
  var nav = document.querySelector(".sidebar");
  if (!nav) { return; }
  var saved = null;
  try { saved = sessionStorage.getItem(KEY); } catch (e) { saved = null; }
  if (saved !== null && !isNaN(parseInt(saved, 10))) {
    nav.scrollTop = parseInt(saved, 10);
  } else {
    var here = nav.querySelector("a.current, a.parent-here");
    if (here && nav.scrollHeight > nav.clientHeight) {
      var top = here.getBoundingClientRect().top - nav.getBoundingClientRect().top + nav.scrollTop;
      if (top + here.offsetHeight > nav.clientHeight) { nav.scrollTop = top - nav.clientHeight / 3; }
    }
  }
  function save() {
    try { sessionStorage.setItem(KEY, String(Math.round(nav.scrollTop))); } catch (e) { /* private mode */ }
  }
  window.addEventListener("pagehide", save);
  nav.addEventListener("click", save);
})();

// Lists that can be put in order (any element marked data-reorder: class videos, sections, audio,
// album videos, gallery sections and their photos or videos). Each row has up and down arrows; this
// adds a handle to drag the row to its place. Either way the row moves at once, is lit up for a moment,
// and the new place is saved in the background (header X-Natya-Fetch, so the page doesn't reload). If
// saving fails, the page reloads to show the order that was kept and why. Without JavaScript the
// arrows work as plain buttons.
(function () {
  "use strict";
  var lists = document.querySelectorAll("[data-reorder]");
  if (!lists.length) { return; }
  var status = document.createElement("div");
  status.className = "sr-only";
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  document.body.appendChild(status);

  function rowsOf(list) {
    return Array.prototype.filter.call(list.children, function (el) { return !!el.querySelector(".move-up"); });
  }
  function rowOf(list, el) {
    while (el && el.parentElement !== list) { el = el.parentElement; }
    return el;
  }
  function renumber(list) {
    rowsOf(list).forEach(function (row, i) {
      var num = row.querySelector(".move-num");
      if (num) { num.textContent = String(i + 1); }
    });
  }
  function light(row) {
    row.classList.remove("just-moved");
    void row.offsetWidth;  // start the animation again
    row.classList.add("just-moved");
  }
  var queue = Promise.resolve();  // moves are saved one after another, in the order they were made
  function save(row, place) {
    queue = queue.then(function () { return send(row, place); });
  }
  function send(row, place) {
    var button = row.querySelector(".move-up");
    var data = new FormData(button.form);
    data.set("direction", String(place));
    var body = new URLSearchParams();
    data.forEach(function (value, name) { if (typeof value === "string") { body.append(name, value); } });
    // a button's own formaction (a gallery card), else its form's action: button.formAction alone
    // gives the page's address when the button has none
    var url = button.hasAttribute("formaction") ? button.formAction : button.form.action;
    return fetch(url, {method: "POST", body: body, credentials: "same-origin",
                               headers: {"X-Natya-Fetch": "1"}})
      .then(function (response) {
        return response.json().then(function (answer) {
          if (!response.ok || !answer.ok) { throw new Error(answer.message || "not saved"); }
        });
      })
      .catch(function () { location.reload(); });
  }
  function moved(list, row) {
    var rows = rowsOf(list);
    var place = rows.indexOf(row) + 1;
    renumber(list);
    light(row);
    status.textContent = "Moved to place " + place + " of " + rows.length + ".";
    save(row, place);
  }

  Array.prototype.forEach.call(lists, function (list) {
    var grid = list.classList.contains("media-grid");
    var dragged = null;
    var startedAt = -1;

    rowsOf(list).forEach(function (row) {
      var handle = document.createElement("button");
      handle.type = "button";
      handle.className = "drag-handle";
      handle.textContent = "⠇⠇";
      handle.title = "Drag to move";
      handle.tabIndex = -1;  // keyboard users have the arrows
      handle.setAttribute("aria-hidden", "true");
      handle.addEventListener("mousedown", function () { row.draggable = true; });
      handle.addEventListener("mouseup", function () { row.draggable = false; });
      var buttons = row.querySelector(".move-btns");
      buttons.insertBefore(handle, buttons.firstChild);
    });

    list.addEventListener("click", function (event) {
      var button = event.target.closest(".move-up, .move-down");
      if (!button || !list.contains(button)) { return; }
      event.preventDefault();
      var row = rowOf(list, button);
      var rows = rowsOf(list);
      var at = rows.indexOf(row);
      var to = button.classList.contains("move-up") ? at - 1 : at + 1;
      if (to < 0 || to >= rows.length) { return; }
      list.insertBefore(row, to < at ? rows[to] : rows[to].nextSibling);
      var again = row.querySelector(button.classList.contains("move-up") ? ".move-up" : ".move-down");
      var top = row.getBoundingClientRect().top;
      if (top < 0 || top > window.innerHeight - 60) { row.scrollIntoView({block: "center"}); }
      if (again && getComputedStyle(again).visibility !== "hidden") { again.focus(); }
      else { (row.querySelector(".move-up, .move-down") || row).focus(); }
      moved(list, row);
    });

    list.addEventListener("dragstart", function (event) {
      var row = rowOf(list, event.target);
      if (!row || !row.draggable) { return; }
      dragged = row;
      startedAt = rowsOf(list).indexOf(row);
      event.dataTransfer.effectAllowed = "move";
      try { event.dataTransfer.setData("text/plain", ""); } catch (e) { /* some browsers need it set */ }
      setTimeout(function () { row.classList.add("dragging"); }, 0);
    });
    list.addEventListener("dragover", function (event) {
      if (!dragged) { return; }
      event.preventDefault();
      var over = rowOf(list, event.target);
      if (!over || over === dragged || rowsOf(list).indexOf(over) < 0) { return; }
      var box = over.getBoundingClientRect();
      var before = grid ? event.clientX < box.left + box.width / 2 : event.clientY < box.top + box.height / 2;
      list.insertBefore(dragged, before ? over : over.nextSibling);
    });
    list.addEventListener("drop", function (event) { if (dragged) { event.preventDefault(); } });
    list.addEventListener("dragend", function () {
      if (!dragged) { return; }
      var row = dragged;
      dragged = null;
      row.draggable = false;
      row.classList.remove("dragging");
      if (rowsOf(list).indexOf(row) !== startedAt) { moved(list, row); }
    });
  });
})();

// Keep your place: when a form is sent, or "Clear filters" is clicked, and the page that comes back is
// the same page, it opens where you were instead of at the top (2026-12-08). A page that goes to a
// particular spot (an address ending in #…, such as a section just saved) goes there instead.
(function () {
  "use strict";
  var KEY = "natya-keep-place";
  function remember() {
    try {
      sessionStorage.setItem(KEY, JSON.stringify({path: location.pathname, y: window.scrollY, at: Date.now()}));
    } catch (e) { /* private mode */ }
  }
  document.addEventListener("submit", function (event) {
    if (!event.defaultPrevented) { remember(); }
  });
  document.addEventListener("click", function (event) {
    if (event.target.closest && event.target.closest("a.clear-filters")) { remember(); }
  });
  var saved = null;
  try { saved = JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch (e) { saved = null; }
  try { sessionStorage.removeItem(KEY); } catch (e) { /* private mode */ }
  if (!saved || saved.path !== location.pathname || location.hash || Date.now() - saved.at > 30000) { return; }
  if ("scrollRestoration" in history) { history.scrollRestoration = "manual"; }
  window.scrollTo(0, saved.y);
  window.addEventListener("load", function () { window.scrollTo(0, saved.y); });
})();

// A class's Details: how people attend and the venue are for workshops and webinars only, so they show
// when one of those is chosen (2026-12-08). The server clears them for a class.
(function () {
  "use strict";
  var format = document.getElementById("format");
  if (!format) { return; }
  function show() {
    var event = format.value === "workshop" || format.value === "webinar";
    document.querySelectorAll("[data-event-only]").forEach(function (el) { el.hidden = !event; });
  }
  format.addEventListener("change", show);
})();

// Prices: only what the chosen way of paying needs is shown. Free has no price; only "Pay for a
// period" has a period and a renewal (review, 2026-12-08). The server ignores the hidden boxes.
(function () {
  "use strict";
  document.querySelectorAll("form[data-price-form]").forEach(function (form) {
    function show() {
      var chosen = form.querySelector('input[name="access"]:checked');
      var access = chosen ? chosen.value : "pay_once";
      form.querySelectorAll("[data-access-paid]").forEach(function (el) { el.hidden = access === "free"; });
      form.querySelectorAll("[data-access-period]").forEach(function (el) { el.hidden = access !== "subscription"; });
      form.querySelectorAll("[data-access-ticket]").forEach(function (el) { el.hidden = access !== "ticket"; });
    }
    form.addEventListener("change", function (event) { if (event.target.name === "access") { show(); } });
  });
})();

// Uploading a picture (app/uploads.py, 2026-12-09). Each picture field marked data-upload gets an
// "Upload from this computer" button (and takes a dropped file). The file goes straight from the
// browser to file storage, with a short-lived upload form from /uploads/start; then the field holds
// the uploaded file's key, and saving the form as usual keeps it (the server checks it and makes its
// web sizes). Without JavaScript the field takes a link, as before.
(function () {
  "use strict";
  var TYPES = ["image/jpeg", "image/png", "image/webp"];
  var MAX = 20 * 1024 * 1024;

  function enhance(input) {
    var form = input.form;
    var only = input.hasAttribute("data-upload-only");
    // data-upload="pdf": a document (a newspaper clipping), not a picture
    var pdf = input.getAttribute("data-upload") === "pdf";
    var types = pdf ? ["application/pdf"] : TYPES;
    var wrongType = pdf ? "Please choose a PDF." : "Please choose a JPEG, PNG or WebP picture.";
    var box = document.createElement("div");
    box.className = "upload-box";
    box.innerHTML = '<button type="button" class="btn upload-choose">Upload from this computer</button>' +
      '<input type="file" accept="' + types.join(",") + '" hidden>' +
      '<button type="button" class="link upload-undo" hidden>Use a link instead</button>' +
      '<span class="upload-status" role="status" aria-live="polite"></span>' +
      '<img class="upload-preview" alt="" hidden>' +
      '<progress class="upload-progress" max="100" value="0" hidden></progress>';
    input.insertAdjacentElement("afterend", box);
    if (only) {
      input.classList.add("sr-only");
      input.tabIndex = -1;
      box.querySelector(".upload-choose").textContent = "Choose a photo";
      box.querySelector(".upload-undo").remove();
    }
    if (pdf) {  // a PDF is only ever uploaded, never a link typed in
      box.querySelector(".upload-choose").textContent = "Upload a PDF from this computer";
      box.querySelector(".upload-undo").remove();
    }
    var picker = box.querySelector('input[type="file"]');
    var status = box.querySelector(".upload-status");
    var preview = box.querySelector(".upload-preview");
    var progress = box.querySelector(".upload-progress");
    var undo = box.querySelector(".upload-undo");
    var originalType = input.type;
    var busy = false;

    function say(text, bad) {
      status.textContent = text;
      status.classList.toggle("error", !!bad);
    }

    function send(file) {
      if (!file) { return; }
      if (types.indexOf(file.type) < 0) { say(wrongType, true); return; }
      if (file.size > MAX) { say("Please choose a file up to 20 MB.", true); return; }
      var token = form && form.querySelector('input[name="csrf_token"]');
      var body = new URLSearchParams({ csrf_token: token ? token.value : "", filename: file.name,
                                       content_type: file.type, size: String(file.size) });
      busy = true;
      say("Uploading " + file.name + "…");
      progress.hidden = false;
      progress.value = 0;
      fetch("/uploads/start", { method: "POST", body: body, credentials: "same-origin",
                                headers: { "X-Natya-Fetch": "1" } })
        .then(function (r) { return r.json().catch(function () { return { ok: false }; }); })
        .then(function (answer) {
          if (!answer.ok) { throw new Error(answer.message || "The upload could not start. Please try again."); }
          var data = new FormData();
          Object.keys(answer.fields).forEach(function (name) { data.append(name, answer.fields[name]); });
          data.append("file", file);  // last, as S3 requires
          return new Promise(function (resolve, reject) {
            var xhr = new XMLHttpRequest();
            xhr.open("POST", answer.url);
            xhr.upload.addEventListener("progress", function (e) {
              if (e.lengthComputable) { progress.value = Math.round(e.loaded * 100 / e.total); }
            });
            xhr.onload = function () {
              if (xhr.status >= 200 && xhr.status < 300) { resolve(answer.key); }
              else { reject(new Error("The upload did not finish. Please try again.")); }
            };
            xhr.onerror = function () { reject(new Error("The upload did not finish. Please check the connection and try again.")); };
            xhr.send(data);
          });
        })
        .then(function (key) {
          input.type = "text";
          input.value = key;
          input.readOnly = true;
          if (!pdf) {
            preview.src = URL.createObjectURL(file);
            preview.hidden = false;
          }
          if (undo) { undo.hidden = false; }
          say("Uploaded " + file.name + ". Save to keep it.");
        })
        .catch(function (err) { say(err.message, true); })
        .then(function () { busy = false; progress.hidden = true; picker.value = ""; });
    }

    box.querySelector(".upload-choose").addEventListener("click", function () { picker.click(); });
    picker.addEventListener("change", function () { send(picker.files[0]); });
    if (undo) {
      undo.addEventListener("click", function () {
        input.value = "";
        input.readOnly = false;
        input.type = originalType;
        preview.hidden = true;
        undo.hidden = true;
        say("");
        input.focus();
      });
    }
    [input, box].forEach(function (zone) {
      zone.addEventListener("dragover", function (e) { e.preventDefault(); box.classList.add("dropping"); });
      zone.addEventListener("dragleave", function () { box.classList.remove("dropping"); });
      zone.addEventListener("drop", function (e) {
        e.preventDefault();
        box.classList.remove("dropping");
        if (e.dataTransfer.files.length) { send(e.dataTransfer.files[0]); }
      });
    });
    if (form) {
      form.addEventListener("submit", function (e) {
        if (busy) { e.preventDefault(); say("Please wait until the upload has finished.", true); }
      });
    }
  }

  document.querySelectorAll("input[data-upload]").forEach(enhance);
})();

// Period pickers (Sales tab, Insights): typed dates are used whatever Period says, so keep the two in
// step: typing a date picks "Choose dates", and picking another period clears the dates.
(function () {
  document.querySelectorAll("form.filters").forEach(function (form) {
    var period = form.querySelector("select[name=period]");
    var dates = form.querySelectorAll("input[name=date_from], input[name=date_to]");
    if (!period || !dates.length) { return; }
    dates.forEach(function (d) {
      d.addEventListener("change", function () { if (d.value) { period.value = "custom"; } });
    });
    period.addEventListener("change", function () {
      if (period.value !== "custom") { dates.forEach(function (d) { d.value = ""; }); }
    });
  });
})();

// Forms marked data-once (the sign-in codes) send once: a second click or Enter while the page is
// still answering does nothing, and the button says so (review, 2026-12-13: a code sent twice signed
// the person out again).
(function () {
  document.querySelectorAll("form[data-once]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (form.dataset.sending) { e.preventDefault(); return; }
      form.dataset.sending = "1";
      form.querySelectorAll("button[type=submit], button:not([type])").forEach(function (b) {
        b.disabled = true;
        b.textContent = "Checking…";
      });
    });
  });
  // Coming back to the page with the browser's Back button: ready to send again.
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) { return; }
    document.querySelectorAll("form[data-once]").forEach(function (form) {
      delete form.dataset.sending;
      form.querySelectorAll("button").forEach(function (b) {
        b.disabled = false;
        if (b.dataset.label) { b.textContent = b.dataset.label; }
      });
    });
  });
  document.querySelectorAll("form[data-once] button").forEach(function (b) { b.dataset.label = b.textContent; });
})();

// A picture's link (data-preview) shows it large over the page, not its storage address in a new tab
// (review, 2026-12-13). Esc, the Close button or a click outside the picture closes it.
(function () {
  var dialog = null;
  function open(link) {
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.className = "picture-dialog";
      dialog.innerHTML = '<figure><img alt=""><figcaption></figcaption></figure>' +
        '<button type="button" class="btn">Close</button>';
      dialog.querySelector("button").addEventListener("click", function () { dialog.close(); });
      dialog.addEventListener("click", function (e) { if (e.target === dialog) { dialog.close(); } });
      document.body.appendChild(dialog);
    }
    var img = dialog.querySelector("img");
    img.src = link.getAttribute("href");
    img.alt = link.dataset.caption || "";
    dialog.querySelector("figcaption").textContent = link.dataset.caption || "";
    dialog.showModal();
  }
  document.addEventListener("click", function (e) {
    var link = e.target.closest && e.target.closest("a[data-preview]");
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey) { return; }
    e.preventDefault();
    open(link);
  });
})();

// A long tick list (ui.pick_list): typing in its box hides the rows that don't match, and says how many
// are ticked. Ticked rows stay shown, so a tick is never hidden from view.
(function () {
  document.querySelectorAll("[data-pick]").forEach(function (box) {
    var find = box.querySelector("[data-pick-find]");
    var count = box.querySelector("[data-pick-count]");
    function update() {
      var words = (find.value || "").toLowerCase().trim();
      box.querySelectorAll("[data-pick-group]").forEach(function (group) {
        var shown = 0;
        group.querySelectorAll("[data-pick-row]").forEach(function (row) {
          var ticked = row.querySelector("input").checked;
          var match = !words || row.textContent.toLowerCase().indexOf(words) !== -1 || ticked;
          row.hidden = !match;
          if (match) { shown += 1; }
        });
        group.hidden = shown === 0;
      });
      var n = box.querySelectorAll("[data-pick-row] input:checked").length;
      count.textContent = n ? n + " ticked" : "";
    }
    box.querySelectorAll("[data-pick-all]").forEach(function (button) {
      button.addEventListener("click", function () {
        var on = button.dataset.pickAll === "1";
        box.querySelectorAll("[data-pick-row]").forEach(function (row) {
          if (!on || !row.hidden) { row.querySelector("input").checked = on; }
        });
        update();
      });
    });
    find.addEventListener("input", update);
    find.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); } });
    box.addEventListener("change", update);
    update();
  });
})();

// A tree table (table[data-tree], the Sales summary's places): each row with places under it has a button
// that opens and closes them; closing also closes everything further down. It starts with only the top
// rows shown. Without JavaScript every row shows, fully opened.
(function () {
  "use strict";
  document.querySelectorAll("table[data-tree]").forEach(function (table) {
    var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));
    var kids = {};
    rows.forEach(function (row) {
      var parent = row.getAttribute("data-parent");
      if (parent) { (kids[parent] = kids[parent] || []).push(row); }
    });
    function button(row) { return row.querySelector(".tree-toggle"); }
    function setOpen(row, open) {
      var b = button(row);
      if (b) { b.setAttribute("aria-expanded", open ? "true" : "false"); }
      (kids[row.getAttribute("data-key")] || []).forEach(function (child) {
        child.hidden = !open;
        if (!open) { setOpen(child, false); }
      });
    }
    rows.forEach(function (row) { if (!row.getAttribute("data-parent")) { setOpen(row, false); } });
    table.addEventListener("click", function (event) {
      var b = event.target.closest(".tree-toggle");
      if (!b) { return; }
      setOpen(b.closest("tr"), b.getAttribute("aria-expanded") !== "true");
    });
    var tools = table.previousElementSibling;
    if (tools && tools.classList.contains("tree-tools")) {
      tools.hidden = false;
      tools.addEventListener("click", function (event) {
        var all = event.target.getAttribute("data-tree-all");
        if (!all) { return; }
        rows.forEach(function (row) {
          if (all === "open") { row.hidden = false; if (button(row)) { button(row).setAttribute("aria-expanded", "true"); } }
        });
        if (all === "close") { rows.forEach(function (row) { if (!row.getAttribute("data-parent")) { setOpen(row, false); } }); }
      });
    }
  });
})();
