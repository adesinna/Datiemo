import type { ReactNode } from "react";

/** The name at the top and one narrow column, for pages with a single message. */
export function PageShell({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto w-full max-w-lg px-5 py-8 sm:px-8 sm:py-14">
      <p className="mb-16 font-display text-xl sm:mb-24">Datiemo</p>
      {children}
    </main>
  );
}
