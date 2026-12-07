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

// Rich text (textarea[data-rich]): a box with a small toolbar, for bold, italic, links and lists
// (app/richtext.py). What is typed is copied into the hidden textarea, so the form posts it as before.
// Pasted text keeps only the same formatting; the server cleans everything again when it is saved.
// Without JavaScript the textarea shows, holding the text with its tags.
(function () {
  "use strict";
  var KEEP = {P: 1, BR: 1, STRONG: 1, EM: 1, A: 1, UL: 1, OL: 1, LI: 1};
  var RENAME = {B: "STRONG", I: "EM", DIV: "P", H1: "P", H2: "P", H3: "P", H4: "P", H5: "P", H6: "P",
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
        if (b.command === "link") { addLink(editor); } else { document.execCommand(b.command, false, null); }
        sync();
      });
      if (b.command !== "link" && b.command !== "unlink") {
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
