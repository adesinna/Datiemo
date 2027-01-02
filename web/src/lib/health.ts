/** What the home page can say about one part of the app. */
export type PartState = "working" | "down" | "unknown";

export type Health = { api: PartState; database: PartState };

// The API answers within about 5 seconds when the database is down, so wait a little longer than that.
const WAIT_MS = 8_000;

/** Asks the API how it is. Never throws: a problem is an answer too. */
export async function checkHealth(): Promise<Health> {
  try {
    const response = await fetch(new URL("/api/health", process.env.API_INTERNAL_URL), {
      cache: "no-store",
      signal: AbortSignal.timeout(WAIT_MS),
    });
    return readHealth(response.status, await response.json());
  } catch (error) {
    console.error("health check failed", (error as Error).name);
    return { api: "down", database: "unknown" };
  }
}

function readHealth(status: number, body: unknown): Health {
  if (status === 200 && field(body, "status") === "ok" && field(body, "database") === "ok") {
    return { api: "working", database: "working" };
  }
  // The API itself sent this, so it is running. Only the database is not.
  if (status === 503 && field(field(body, "error"), "code") === "BUSY") {
    return { api: "working", database: "down" };
  }
  return { api: "down", database: "unknown" };
}

function field(value: unknown, name: string): unknown {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>)[name] : undefined;
}
