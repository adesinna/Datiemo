"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { ActionButton } from "./action-button";

const WAIT_MS = 10_000;

export function CheckAgain() {
  const router = useRouter();
  const [checking, startChecking] = useTransition();
  const [offline, setOffline] = useState(false);

  function check() {
    startChecking(async () => {
      // With no signal, a refresh makes the browser leave the page. So ask for something small first.
      const reached = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(WAIT_MS) }).then(
        () => true, // even an error means the website answered
        () => false,
      );
      startChecking(() => {
        setOffline(!reached);
        if (reached) router.refresh();
      });
    });
  }

  return (
    <>
      {/* aria-disabled, not disabled, so a keyboard user keeps their place. */}
      <ActionButton
        aria-disabled={checking}
        onClick={() => {
          if (!checking) check();
        }}
      >
        {checking ? "Checking…" : "Check again"}
      </ActionButton>
      <p role="status" className="mt-4 text-bad">
        {offline ? "We can't reach Datiemo. Check your signal and try again." : null}
      </p>
    </>
  );
}
