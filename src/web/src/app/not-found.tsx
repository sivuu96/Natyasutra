import Link from "next/link";

export default function NotFound() {
  return (
    <section className="container-site py-24 text-center">
      <p className="font-semibold text-brand-pink">404</p>
      <h1 className="mt-2 text-4xl font-bold">This page isn&apos;t here</h1>
      <p className="mt-4 text-ink-muted">It may have moved, or it isn&apos;t published yet.</p>
      <Link href="/" className="mt-8 inline-block rounded-(--radius-button) bg-brand-pink px-8 py-3.5 font-bold text-white hover:bg-brand-pink-light">
        Go to the home page
      </Link>
    </section>
  );
}
