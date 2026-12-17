import Link from "next/link";

export function Logo({ light = false }: { light?: boolean }) {
  return (
    <Link href="/" aria-label="NatyaSutra home" className="font-display text-2xl font-bold tracking-tight">
      <span className={light ? "text-white" : "text-brand-purple"}>Natya</span>
      <span className="text-brand-pink">Sutra</span>
    </Link>
  );
}
