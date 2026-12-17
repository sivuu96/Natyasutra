"use client";

/** When a page can't be put together (the site API is down or answered with an error). */
export default function Error({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <section className="container-site py-24 text-center">
      <h1 className="text-4xl font-bold">This page couldn&apos;t be loaded</h1>
      <p className="mt-4 text-ink-muted">Something went wrong on our side. Please try again in a moment.</p>
      <button type="button" onClick={reset}
        className="mt-8 rounded-(--radius-button) bg-brand-pink px-8 py-3.5 font-bold text-white hover:bg-brand-pink-dark">
        Try again
      </button>
    </section>
  );
}
