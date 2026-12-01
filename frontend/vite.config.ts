import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Node globals without pulling in @types/node for this one line.
declare const process: { env: Record<string, string | undefined> };

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // Set CHATSPECTRE_API to point the dev server at another backend, e.g. a second API on a copy of the DB.
      "/api": process.env.CHATSPECTRE_API ?? "http://127.0.0.1:8000",
    },
  },
});
