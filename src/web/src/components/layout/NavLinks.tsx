"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { NAV } from "@/lib/site";

/** Whether a nav link is the section the visitor is in: its own page, or a page under it (/gurus/12-name). */
export function isCurrent(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** The main sections, with the current one marked (aria-current, and the pink of a hover). Rendered on the
 * server too, so the mark is there without JavaScript. */
export function NavLinks({ className, currentClassName }: { className: string; currentClassName: string }) {
  const pathname = usePathname() ?? "/";
  return NAV.map((item) => {
    const current = isCurrent(pathname, item.href);
    return (
      <Link key={item.href} href={item.href} aria-current={current ? "page" : undefined}
        className={current ? `${className} ${currentClassName}` : className}>
        {item.label}
      </Link>
    );
  });
}
