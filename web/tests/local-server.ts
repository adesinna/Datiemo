import { createServer, type RequestListener, type Server } from "node:http";
import type { AddressInfo } from "node:net";

export type LocalServer = { url: string; close: () => Promise<void> };

/** Starts a real HTTP server on a free port. */
export async function startServer(listener: RequestListener): Promise<LocalServer> {
  const server: Server = createServer(listener);
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const { port } = server.address() as AddressInfo;
  return {
    url: `http://127.0.0.1:${port}`,
    close: () =>
      new Promise((resolve, reject) => {
        server.closeAllConnections();
        server.close((error) => (error ? reject(error) : resolve()));
      }),
  };
}

/** An address where nothing is listening: a server is opened there, then closed. */
export async function closedAddress(): Promise<string> {
  const server = await startServer(() => {});
  await server.close();
  return server.url;
}
