import Link from "next/link";
import type { Cta } from "@/lib/contract.gen";

/** A call to action in one of the five button styles (cms_cta_style). ``onDark`` is for buttons on a picture or
 * the purple background. */
const STYLES: Record<Cta["style"], { light: string; dark: string }> = {
  primary: {
    light: "bg-brand-pink text-white hover:bg-brand-pink-light hover:shadow-(--shadow-pink) px-8 py-3.5 rounded-(--radius-button) font-bold",
    dark: "bg-brand-pink text-white hover:bg-brand-pink-light hover:shadow-(--shadow-pink) px-8 py-3.5 rounded-(--radius-button) font-bold",
  },
  ghost: {
    light: "border border-brand-pink text-brand-pink hover:bg-brand-pink hover:text-white px-8 py-3.5 rounded-(--radius-button) font-bold",
    dark: "border border-white bg-white/5 text-white backdrop-blur hover:bg-white hover:text-brand-purple px-8 py-3.5 rounded-(--radius-button) font-bold",
  },
  inline: {
    light: "text-brand-pink hover:text-brand-pink-dark font-semibold underline-offset-4 hover:underline",
    dark: "text-white hover:text-brand-pink-light font-semibold underline-offset-4 hover:underline",
  },
  // Sticky: stays at the foot of a small screen while the page scrolls; a normal button from md up.
  sticky: {
    light: "bg-brand-pink text-white px-8 py-3.5 rounded-(--radius-button) font-bold max-md:fixed max-md:inset-x-4 max-md:bottom-4 max-md:z-40 max-md:shadow-(--shadow-pink)",
    dark: "bg-brand-pink text-white px-8 py-3.5 rounded-(--radius-button) font-bold max-md:fixed max-md:inset-x-4 max-md:bottom-4 max-md:z-40 max-md:shadow-(--shadow-pink)",
  },
  floating: {
    light: "fixed bottom-6 right-6 z-40 bg-brand-pink text-white px-6 py-3 rounded-full font-bold shadow-(--shadow-pink)",
    dark: "fixed bottom-6 right-6 z-40 bg-brand-pink text-white px-6 py-3 rounded-full font-bold shadow-(--shadow-pink)",
  },
};

export function Button({ cta, onDark = false, className = "" }: { cta: Cta; onDark?: boolean; className?: string }) {
  const style = STYLES[cta.style] ?? STYLES.inline;
  const external = /^https?:\/\//.test(cta.url);
  const classes = `inline-block text-center transition-all ${onDark ? style.dark : style.light} ${className}`;
  const label = cta.style === "inline" ? <>{cta.label} <span aria-hidden="true">→</span></> : cta.label;
  if (external) {
    return <a href={cta.url} className={classes} rel="noopener" data-cta-style={cta.style}>{label}</a>;
  }
  return <Link href={cta.url} className={classes} data-cta-style={cta.style}>{label}</Link>;
}
