import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// dev: `npm run dev` proxies the API to the running backend
// demo: VITE_DEMO=1 (npm run build:demo); VITE_BASE sets the sub-path, e.g. /media-manager/ on GitHub Pages
export default defineConfig({
  // built assets live under /media/; the backend strips that prefix when opened directly on :8765
  base: process.env.VITE_BASE || (process.env.NODE_ENV === "production" && !process.env.VITE_DEMO ? "/media/" : "/"),
  plugins: [react(), tailwindcss()],
  server: { proxy: { "/api": "http://127.0.0.1:8765", "/img": "http://127.0.0.1:8765" } },
  build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 900 },
});
