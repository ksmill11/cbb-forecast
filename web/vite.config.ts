import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The project page lives at https://<user>.github.io/cbb-forecast/. Pages use #/ addresses, so
// refreshing any of them works on GitHub Pages.
export default defineConfig({ base: "/cbb-forecast/", plugins: [react()] });
