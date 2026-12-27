import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The UI is served in a browser against the loopback backend. In development the
// API is proxied so the app sees one origin and the bearer token never crosses a
// cross-origin boundary.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8765", changeOrigin: false } },
  },
  build: { outDir: "dist", sourcemap: false },
});
