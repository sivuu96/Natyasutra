/** A block's frame: its title (an h2) and width. Blocks that fill the screen (hero) don't use it. */
export function Section({ title, children, className = "", id, intro }:
  { title?: string; children: React.ReactNode; className?: string; id?: string; intro?: string }) {
  return (
    <section className={`container-site py-12 md:py-16 ${className}`} aria-labelledby={title && id ? id : undefined}>
      {title && <h2 id={id} className="mb-3 text-2xl font-bold md:text-3xl">{title}</h2>}
      {intro && <p className="mb-8 max-w-2xl text-ink-muted">{intro}</p>}
      {title && !intro && <div className="mb-8" />}
      {children}
    </section>
  );
}
