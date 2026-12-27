import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { createServer } from "node:http";

// Dev-only SSE endpoints for the streaming tests. Playwright's route
// fulfilment always closes a body, so the stream states need a real socket, and
// it has to share the app's origin or the browser blocks the request.
function sseFixture() {
  return {
    name: "sse-fixture",
    apply: "serve" as const,
    configureServer(server: { middlewares: { use: (path: string, fn: unknown) => void } }) {
      server.middlewares.use("/sse-fixture", (req: any, res: any) => {
        res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-store" });
        if (req.url?.startsWith("/done")) {
          res.write('id: 1\nevent: chunk\ndata: {"text":"Hello "}\n\n');
          res.write('id: 2\nevent: chunk\ndata: {"text":"world "}\n\n');
          res.write('event: job.done\ndata: {"status":"done"}\n\n');
          res.end();
          return;
        }
        // Never-ending: the user has to stop it.
        let id = 1;
        const timer = setInterval(() => {
          res.write(`id: ${id}\nevent: chunk\ndata: ${JSON.stringify({ index: id, text: `word${id} ` })}\n\n`);
          id += 1;
        }, 100);
        req.on("close", () => clearInterval(timer));
      });
    },
  };
}

// The UI is served in a browser against the loopback backend. In development the
// API is proxied so the app sees one origin and the bearer token never crosses a
// cross-origin boundary.
export default defineConfig({
  plugins: [react(), sseFixture()],
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8765", changeOrigin: false } },
  },
  build: { outDir: "dist", sourcemap: false },
});
