import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Node globals without pulling in @types/node for this one line.
declare const process: { env: Record<string, string | undefined> };

export default defineConfig({
  plugins: [react()],
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          // Pages already load on demand (see main.tsx). What every page needs up front is split by library, so no
          // single chunk passes the 500 kB warning and an app update doesn't invalidate the cached vendor code.
          // "$initial" keeps these groups to modules the first screen loads, so a component only one page uses (the
          // data grid, Select) still arrives with that page.
          groups: [
            { name: "react", test: /node_modules[\\/](react|react-dom|scheduler|react-router)[\\/]/, tags: ["$initial"], priority: 2 },
            { name: "mui", test: /node_modules[\\/](@mui|@emotion|@popperjs|react-transition-group|stylis)[\\/]/, tags: ["$initial"], priority: 1 },
          ],
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      // Set CHATSPECTRE_API to point the dev server at another backend, e.g. a second API on a copy of the DB.
      "/api": process.env.CHATSPECTRE_API ?? "http://127.0.0.1:8000",
    },
  },
});
