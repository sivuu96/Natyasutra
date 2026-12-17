import sanitizeHtml from "sanitize-html";

/** The tags the admin's editor makes. The admin cleans text when it is saved; it is cleaned again here, so a
 * page can never carry a script even if something got past the admin. */
const ALLOWED: sanitizeHtml.IOptions = {
  allowedTags: ["p", "br", "strong", "b", "em", "i", "u", "s", "h2", "h3", "h4", "ul", "ol", "li", "blockquote",
    "a", "img", "figure", "figcaption", "span", "hr", "table", "thead", "tbody", "tr", "th", "td"],
  allowedAttributes: { a: ["href", "title", "target", "rel"], img: ["src", "alt", "width", "height"], th: ["scope"] },
  allowedSchemes: ["https", "mailto", "tel"],
  allowedSchemesByTag: { img: ["https"] },
  allowProtocolRelative: false,
  transformTags: {
    a: (tag, attribs) => ({
      tagName: "a",
      attribs: attribs.target === "_blank" ? { ...attribs, rel: "noopener noreferrer" } : attribs,
    }),
  },
};

export function clean(html: string): string {
  return sanitizeHtml(html, ALLOWED);
}

const LOOKS_LIKE_HTML = /<\/?[a-z][\s\S]*>/i;

/** Text from a slot: HTML from the editor, or plain text whose blank lines are paragraphs. */
export function RichText({ value, className = "" }: { value: string; className?: string }) {
  if (LOOKS_LIKE_HTML.test(value)) {
    return <div className={`prose-site ${className}`} dangerouslySetInnerHTML={{ __html: clean(value) }} />;
  }
  return (
    <div className={`prose-site ${className}`}>
      {value.split(/\n\s*\n/).map((para, i) => <p key={i}>{para.trim()}</p>)}
    </div>
  );
}
