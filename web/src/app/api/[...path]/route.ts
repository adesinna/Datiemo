// Every /api/* request goes to FastAPI, with only the headers it needs.
const PASS_ON = ["accept", "content-type", "cookie", "origin", "user-agent", "x-invite-token", "x-photo-token"];
const DROP_FROM_ANSWER = ["connection", "keep-alive", "transfer-encoding", "content-encoding", "content-length"];

function clientIp(request: Request): string {
  const parts = (request.headers.get("x-forwarded-for") ?? "").split(",").map((p) => p.trim()).filter(Boolean);
  return parts[parts.length - Number(process.env.CLIENT_IP_FROM_END || "1")] ?? "unknown";
}

async function passOn(request: Request, ctx: RouteContext<"/api/[...path]">): Promise<Response> {
  const { path } = await ctx.params;
  const headers = new Headers({ "x-client-ip": clientIp(request) });
  for (const name of PASS_ON) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  try {
    const target = new URL("/api/" + path.map(encodeURIComponent).join("/"), process.env.API_INTERNAL_URL);
    target.search = new URL(request.url).search;
    const answer = await fetch(target, {
      method: request.method, headers, redirect: "manual", cache: "no-store",
      signal: AbortSignal.timeout(60_000),
      ...(hasBody ? { body: request.body, duplex: "half" } : {}),
    } as RequestInit);
    const out = new Headers(answer.headers);
    for (const name of DROP_FROM_ANSWER) out.delete(name);
    return new Response(answer.body, { status: answer.status, headers: out });
  } catch (error) {
    console.error("api not reachable", (error as Error).name);
    return Response.json(
      { error: { code: "BUSY", message: "We can't reach the server. Please try again in a minute." } },
      { status: 503 },
    );
  }
}

export { passOn as GET, passOn as POST, passOn as PUT, passOn as PATCH, passOn as DELETE };
