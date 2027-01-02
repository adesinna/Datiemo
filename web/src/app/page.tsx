import type { Metadata } from "next";
import { connection } from "next/server";

import { CheckAgain } from "@/components/check-again";
import { HealthStatus } from "@/components/health-status";
import { checkHealth } from "@/lib/health";

export const metadata: Metadata = {
  title: { absolute: "Datiemo: is it working?" },
  description: "Shows whether the Datiemo API and database are working right now.",
};

export default async function HomePage() {
  await connection(); // Without this, the build would ask the API too.
  const health = await checkHealth();
  return (
    <HealthStatus health={health}>
      <CheckAgain />
    </HealthStatus>
  );
}
