import Link from "next/link";
import { Logo } from "./Logo";
import { NavLinks } from "./NavLinks";

function SearchIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth={2}>
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" strokeLinecap="round" />
    </svg>
  );
}

/** The header of every page: logo, the main sections, search and sign in. Works without JavaScript (the small
 * screen menu is a <details>). */
export function SiteHeader() {
  return (
    <header className="sticky top-0 z-50 border-b border-line bg-white/95 backdrop-blur">
      <div className="container-site flex h-(--spacing-nav) items-center gap-6">
        <Logo />
        <nav aria-label="Main" className="hidden flex-1 items-center gap-6 lg:flex">
          <NavLinks className="font-medium text-gray-700 hover:text-brand-pink"
            currentClassName="!text-brand-pink underline decoration-2 underline-offset-8" />
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <Link href="/search" aria-label="Search"
            className="inline-flex size-10 items-center justify-center rounded-full text-gray-600 hover:bg-brand-purple/5">
            <SearchIcon />
          </Link>
          <Link href="/sign-in"
            className="hidden rounded-(--radius-button) bg-brand-pink px-5 py-2 font-semibold text-white hover:bg-brand-pink-dark sm:inline-block">
            Sign in
          </Link>
          <details className="group relative lg:hidden">
            <summary aria-label="Menu"
              className="flex size-10 cursor-pointer list-none items-center justify-center rounded-full hover:bg-brand-purple/5 [&::-webkit-details-marker]:hidden">
              <svg aria-hidden="true" viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth={2}>
                <path d="M4 7h16M4 12h16M4 17h16" strokeLinecap="round" />
              </svg>
            </summary>
            <nav aria-label="Main (small screens)"
              className="absolute right-0 mt-2 w-64 rounded-(--radius-card) border border-line bg-white p-2 shadow-(--shadow-card-hover)">
              <NavLinks className="block rounded-lg px-4 py-3 font-medium text-gray-700 hover:bg-brand-pink-soft hover:text-brand-pink-dark"
                currentClassName="bg-brand-pink-soft !text-brand-pink-dark" />
              <Link href="/sign-in" className="block rounded-lg px-4 py-3 font-semibold text-brand-pink hover:bg-brand-pink-soft hover:text-brand-pink-dark">
                Sign in
              </Link>
            </nav>
          </details>
        </div>
      </div>
    </header>
  );
}
