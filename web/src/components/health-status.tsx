import type { ReactNode } from "react";

import type { Health, PartState } from "@/lib/health";

import { PageShell } from "./page-shell";
import { SeatMark } from "./seat-mark";

type State = PartState | "checking";

const LABEL: Record<State, string> = {
  working: "Working",
  down: "Not answering",
  unknown: "Can't tell yet",
  checking: "Checking",
};

const COLOR: Record<State, string> = {
  working: "text-good",
  down: "text-bad",
  unknown: "text-muted",
  checking: "text-muted",
};

function summary(health: Health | null): { title: string; text: string } {
  if (health === null) {
    return { title: "Checking Datiemo", text: "This takes a few seconds at most." };
  }
  if (health.api !== "working") {
    return {
      title: "We can't reach the server",
      text: "Please try again in a minute.",
    };
  }
  if (health.database !== "working") {
    return {
      title: "The database is not answering",
      text: "Please try again in a minute.",
    };
  }
  return { title: "Everything is working", text: "The API and the database are both answering." };
}

/** Shows how the app is doing. `health` is null while we wait for the answer. */
export function HealthStatus({ health, children }: { health: Health | null; children?: ReactNode }) {
  const { title, text } = summary(health);
  return (
    <PageShell>
      <div aria-live="polite">
        <h1 className="font-display text-4xl leading-tight text-balance sm:text-5xl">{title}</h1>
        <p className="mt-4 text-lg leading-relaxed text-muted">{text}</p>
      </div>

      <ul className="mt-10 divide-y divide-line rounded-2xl border border-line bg-card px-5">
        <Part name="API" state={health?.api ?? "checking"} />
        <Part name="Database" state={health?.database ?? "checking"} />
      </ul>

      {children ? <div className="mt-8">{children}</div> : null}
    </PageShell>
  );
}

function Part({ name, state }: { name: string; state: State }) {
  return (
    <li className="flex items-center gap-4 py-4">
      <span className={COLOR[state]}>
        <SeatMark filled={state === "working"} waiting={state === "checking"} />
      </span>
      <span className="font-medium">{name}</span>
      <span className={`ml-auto text-right ${COLOR[state]}`}>{LABEL[state]}</span>
    </li>
  );
}
