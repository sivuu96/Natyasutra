import type { Intent } from "@/lib/contract.gen";
import type { VisitorState } from "@/lib/visitor";

const DEPTH: Record<string, string> = {
  none: "nothing personalised",
  hints: "hints",
  partial: "partly personalised",
  full: "fully personalised",
};

/** The bar while the site is seen as a mock visitor state (lib/visitor.ts): who, what the composer made of it,
 * the other states, and the way out. */
export function VisitorBar({ address, state, states, intent }:
  { address: string; state: VisitorState; states: VisitorState[]; intent: Intent }) {
  const link = (code: string) => `/visitor?${new URLSearchParams({ state: code, path: address })}`;
  const depth = intent.is_coherent ? DEPTH[intent.personalization_depth] ?? intent.personalization_depth
    : "nothing personalised (mixed signals)";
  return (
    <div role="status" data-visitor-bar
         className="sticky top-0 z-50 bg-indigo-900 px-4 py-2 text-sm text-white">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-1">
        <span>
          <strong>Seeing the site as: {state.label}.</strong>{" "}
          Confidence {Math.round(intent.overall_confidence * 100)}%, {depth}.{" "}
          <span className="text-indigo-200">{state.description}</span>
        </span>
        <nav aria-label="Visitor states" className="flex flex-wrap gap-x-3">
          {states.map((s) => s.code === state.code
            ? <span key={s.code} aria-current="true" className="font-semibold">{s.label}</span>
            : <a key={s.code} href={link(s.code)} className="underline">{s.label}</a>)}
        </nav>
        <a href={`/visitor/exit?${new URLSearchParams({ path: address })}`} className="ml-auto font-semibold underline">
          Leave
        </a>
      </div>
    </div>
  );
}
