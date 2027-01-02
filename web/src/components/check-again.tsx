"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { ActionButton } from "./action-button";

export function CheckAgain() {
  const router = useRouter();
  const [checking, startChecking] = useTransition();
  return (
    // aria-disabled, not disabled, so a keyboard user keeps their place.
    <ActionButton
      aria-disabled={checking}
      onClick={() => {
        if (!checking) startChecking(() => router.refresh());
      }}
    >
      {checking ? "Checking…" : "Check again"}
    </ActionButton>
  );
}
