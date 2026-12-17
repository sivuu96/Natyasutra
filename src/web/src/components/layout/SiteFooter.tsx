import Link from "next/link";
import { ABOUT_LINE, CONTACT, FOOTER_COLUMNS } from "@/lib/site";
import { Logo } from "./Logo";

export function SiteFooter() {
  return (
    <footer className="mt-16 bg-brand-purple text-white/80">
      <div className="container-site grid gap-10 py-14 md:grid-cols-2 lg:grid-cols-5">
        <div className="lg:col-span-2">
          <Logo light />
          <p className="mt-4 max-w-md text-sm leading-relaxed">{ABOUT_LINE}</p>
        </div>
        {FOOTER_COLUMNS.map((col) => (
          <div key={col.title}>
            <h2 className="mb-4 text-sm font-semibold uppercase tracking-wider text-white">{col.title}</h2>
            <ul className="space-y-2 text-sm">
              {col.links.map((l) => (
                <li key={l.href}><Link href={l.href} className="hover:text-brand-pink-light">{l.label}</Link></li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t border-white/10">
        <div className="container-site flex flex-col gap-3 py-6 text-sm md:flex-row md:items-center md:justify-between">
          <p>© {new Date().getFullYear()} NatyaSutra. All rights reserved.</p>
          <p className="flex flex-wrap gap-x-6 gap-y-2">
            <a href={`mailto:${CONTACT.email}`} className="hover:text-brand-pink-light">{CONTACT.email}</a>
            <a href={`tel:${CONTACT.tel}`} className="hover:text-brand-pink-light">{CONTACT.phone}</a>
            <Link href="/privacy-policy" className="hover:text-brand-pink-light">Privacy policy</Link>
            <Link href="/terms-and-conditions" className="hover:text-brand-pink-light">Terms and conditions</Link>
          </p>
        </div>
      </div>
    </footer>
  );
}
