"use client";

import { ActionButton } from "@/components/action-button";
import { PageShell } from "@/components/page-shell";

export default function ErrorPage({ retry }: { error: unknown; retry: () => void }) {
  return (
    <PageShell>
      <h1 className="font-display text-4xl leading-tight text-balance sm:text-5xl">This page did not load</h1>
      <p className="mt-4 mb-8 text-lg leading-relaxed text-muted">Please try again in a minute.</p>
      <ActionButton onClick={() => retry()}>Try again</ActionButton>
    </PageShell>
  );
}
