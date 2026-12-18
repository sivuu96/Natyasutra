import { dateTime } from "@/lib/format";

/** The bar on every page while preview is on (lib/preview.ts): what is shown, and the way out. */
export function PreviewBar({ address, at, ended }: { address: string; at: string | null; ended: boolean }) {
  const exit = `/preview/exit?${new URLSearchParams({ path: address })}`;
  return (
    <div role="status" data-preview-bar
         className="sticky top-0 z-50 flex flex-wrap items-center justify-center gap-x-4 gap-y-1 bg-amber-300 px-4 py-2 text-sm text-black">
      {ended ? (
        <span><strong>Your preview link has expired.</strong> This is the live page. Open a new preview from the admin.</span>
      ) : (
        <span>
          <strong>Preview.</strong> Drafts and pages that are switched off are shown
          {at ? <>, as the site will be on {dateTime(at)}</> : null}. Only you see this.
        </span>
      )}
      <a href={exit} className="font-semibold underline">Leave preview</a>
    </div>
  );
}
