"""Rich text: the formatting a description can have, and the cleaner every description goes through.

Descriptions (a class's, an article's, an art form's, a programme's, a person's biography, a page's
titled sections) are edited with a small toolbar (static/admin.js): bold, italic, links, bulleted and
numbered lists, paragraphs and line breaks (2026-12-07), and headings in two sizes (2026-12-10: a class's
or art form's long text is one description with headings, not separate sections). Whatever arrives,
typed, pasted from Word or a web page, or posted by hand, is cleaned here before it is saved: only those
are kept, as <p>, <h2>, <h3>, <br>, <strong>, <em>, <a href>, <ul>, <ol> and <li>. A larger heading
(<h1>) becomes <h2>, a smaller one (<h4> to <h6>) <h3>. Anything else is dropped, keeping its words (a
<span> just its text); scripts, styles, frames and pictures are dropped
whole. A link must go to a web address (https:// or http://), an email address (mailto:) or a page
of the site (/...); any other link keeps its words only. So what is stored is always safe to show,
and looks the same everywhere on the site.

Short descriptions and search-engine text stay plain text: they are shown in cards and by Google.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

BLOCKS = {"p", "h2", "h3", "ul", "ol"}
TEXT_BLOCKS = {"p", "h2", "h3"}  # blocks of words (not lists)
INLINE = {"strong", "em", "a"}
RENAME = {"b": "strong", "i": "em", "div": "p", "h1": "h2", "h4": "h3", "h5": "h3", "h6": "h3", "blockquote": "p", "pre": "p", "address": "p", "section": "p", "article": "p",
          "header": "p", "footer": "p", "figcaption": "p", "tr": "p", "dl": "p", "dt": "p", "dd": "p"}
DROP = {"script", "style", "iframe", "object", "embed", "head", "title", "template", "noscript", "svg",
        "math", "img", "video", "audio", "canvas", "form", "input", "button", "select", "textarea", "meta",
        "link", "base"}
TAG = re.compile(r"</?(p|br|div|span|strong|b|em|i|u|a|ul|ol|li|h[1-6]|table|font|script|style|iframe|img)[\s/>]", re.I)
LINK = re.compile(r"^(https?://[^\s<>\"]+|mailto:[^\s<>\"]+|/(?![/\\])[^\s<>\"]*)$", re.I)  # not //host or /\host: another site


class _Node:
    def __init__(self, tag: str | None, href: str | None = None):
        self.tag, self.href, self.children = tag, href, []


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node(None)
        self.stack = [self.root]
        self.skip = 0

    @property
    def here(self) -> _Node:
        return self.stack[-1]

    def _close_to(self, tags: set[str], stop_at: set[str] = frozenset()) -> None:
        """Close open elements down to (and including) the nearest one in tags, not past stop_at."""
        for i in range(len(self.stack) - 1, 0, -1):
            tag = self.stack[i].tag
            if tag in stop_at:
                return
            if tag in tags:
                del self.stack[i:]
                return

    def _inside(self, tag: str) -> bool:
        return any(n.tag == tag for n in self.stack)

    def handle_starttag(self, tag, attrs):
        if tag in DROP:
            if tag not in ("img", "input", "meta", "link", "base"):  # void: nothing to skip
                self.skip += 1
            return
        if self.skip:
            return
        if tag in ("td", "th"):
            self.here.children.append(" ")
            return
        tag = RENAME.get(tag, tag)
        if tag == "br":
            self.here.children.append(_Node("br"))
            return
        if tag == "li":
            self._close_to({"li"}, stop_at={"ul", "ol"})
            if self.here.tag not in ("ul", "ol"):
                self._open("ul")
            self._open("li")
        elif tag in BLOCKS:
            # a paragraph or list ends the paragraph it is in, and any bold or link around it
            if tag in TEXT_BLOCKS and self._inside("li"):  # a list item holds words only
                if self.here.tag == "li" and self.here.children:
                    self.here.children.append(_Node("br"))
                return
            self._close_to(TEXT_BLOCKS, stop_at={"li"})
            while self.here.tag in INLINE:
                self.stack.pop()
            self._open(tag)
        elif tag in INLINE:
            href = None
            if tag == "a":
                href = (dict(attrs).get("href") or "").strip()
                if not LINK.match(href):
                    return  # keeps the words only
            self._open(tag, href)
        # anything else (span, font, u, table, td...): its words only

    def _open(self, tag: str, href: str | None = None) -> None:
        node = _Node(tag, href)
        self.here.children.append(node)
        self.stack.append(node)

    def handle_endtag(self, tag):
        if tag in DROP:
            if tag not in ("img", "input", "meta", "link", "base") and self.skip:
                self.skip -= 1
            return
        if self.skip:
            return
        tag = RENAME.get(tag, tag)
        if tag in TEXT_BLOCKS and self._inside("li"):
            return
        if tag in BLOCKS | INLINE | {"li"}:
            self._close_to({tag})

    def handle_data(self, data):
        if not self.skip and data:
            self.here.children.append(data)


def _has_words(node) -> bool:
    if isinstance(node, str):
        return bool(node.strip())
    return any(_has_words(c) for c in node.children)


def _inline_html(children) -> str:
    out = []
    for c in children:
        if isinstance(c, str):
            out.append(html.escape(c.replace("\xa0", " "), quote=False))
        elif c.tag == "br":
            out.append("<br>")
        elif c.tag in INLINE:
            inner = _inline_html(c.children)
            if not inner.strip():
                out.append(inner)
            elif c.tag == "a":
                out.append(f'<a href="{html.escape(c.href, quote=True)}">{inner}</a>')
            else:
                out.append(f"<{c.tag}>{inner}</{c.tag}>")
        else:  # a block inside inline text: its words
            out.append(_inline_html(c.children))
    return out and _tidy("".join(out)) or ""


def _tidy(inline: str) -> str:
    inline = re.sub(r"[ \t\r\n]+", " ", inline)
    inline = re.sub(r"\s*<br>\s*", "<br>", inline)
    inline = re.sub(r"^(<br>|\s)+|(<br>|\s)+$", "", inline)
    return inline


def _list_html(node) -> str:
    items = []
    loose = []
    for c in node.children + [None]:
        if c is None or (not isinstance(c, str) and c.tag == "li"):
            if loose and any(_has_words(x) for x in loose):
                items.append(_inline_html(loose))
            loose = []
            if c is not None:
                inline = [x for x in c.children if isinstance(x, str) or x.tag not in ("ul", "ol")]
                nested = "".join(_list_html(x) for x in c.children if not isinstance(x, str) and x.tag in ("ul", "ol"))
                text_html = _inline_html(inline)
                if text_html or nested:
                    items.append(text_html + nested)
        elif not isinstance(c, str) and c.tag in ("ul", "ol"):
            nested = _list_html(c)
            if nested:
                items.append(nested)
        else:
            loose.append(c)
    return f"<{node.tag}>" + "".join(f"<li>{i}</li>" for i in items) + f"</{node.tag}>" if items else ""


def clean(value: str | None) -> str:
    """The safe, tidy HTML of a description, or "" when it has no words."""
    if not value or not value.strip():
        return ""
    if not TAG.search(value):  # plain text, as typed before rich text: blank lines make paragraphs
        return from_text(value)
    parser = _Parser()
    parser.feed(value)
    parser.close()
    out, loose = [], []
    for c in parser.root.children + [None]:
        if c is None or (not isinstance(c, str) and c.tag in BLOCKS):
            if loose and any(_has_words(x) for x in loose):
                out.append(f"<p>{_inline_html(loose)}</p>")
            loose = []
            if c is not None and c.tag in TEXT_BLOCKS:
                inner = _inline_html(c.children)
                if re.sub(r"<[^>]+>|\s", "", inner):
                    out.append(f"<{c.tag}>{inner}</{c.tag}>")
            elif c is not None:
                out.append(_list_html(c))
        else:
            loose.append(c)
    return "".join(out)


def from_text(value: str | None) -> str:
    """Plain text to rich text: a blank line starts a paragraph, a line break stays one, and lines that
    all start with "- " make a bulleted list."""
    out = []
    for block in re.split(r"\n\s*\n", (value or "").replace("\r\n", "\n").strip()):
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        if all(line.startswith(("- ", "• ")) for line in lines):
            out.append("<ul>" + "".join(f"<li>{html.escape(line[2:].strip(), quote=False)}</li>" for line in lines)
                       + "</ul>")
        else:
            out.append("<p>" + "<br>".join(html.escape(line, quote=False) for line in lines) + "</p>")
    return "".join(out)


def plain(value: str | None) -> str:
    """The words of rich text, for the history, search and checks: paragraphs apart, list items as "- "."""
    text_value = value or ""
    text_value = re.sub(r"<li[^>]*>", "\n- ", text_value, flags=re.I)
    text_value = re.sub(r"</(p|ul|ol|div|h\d)>", "\n\n", text_value, flags=re.I)
    text_value = re.sub(r"<br\s*/?>", "\n", text_value, flags=re.I)
    text_value = html.unescape(re.sub(r"<[^>]+>", "", text_value)).replace("\xa0", " ")
    lines = [line.rstrip() for line in text_value.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def is_empty(value: str | None) -> bool:
    return not plain(value)
