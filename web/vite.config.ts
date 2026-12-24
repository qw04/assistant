import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode, command }) => {
  const forTests = mode === "test";
  return {
    base: "/app/",
    plugins: [react()],
    build: {
      outDir: forTests ? "dist-test" : "dist",
      // Only the build for tests holds the gallery of shared parts, and maps to measure coverage.
      sourcemap: forTests,
      rolldownOptions: { input: forTests ? ["index.html", "gallery.html"] : ["index.html"] },
      // The gateway lets the browser load files only, not content written into the page.
      assetsInlineLimit: 0,
    },
    server: command === "serve" ? { proxy: { "^/(?!app(/|$))": theApi(mode) } } : {},
  };
});

/**
 * Passes everything outside /app on to the gateway. Until sign-in exists it adds the API token
 * here, in the development server, so the app itself never holds it.
 */
function theApi(mode: string) {
  const env = loadEnv(mode, "..", "");
  const token = env.API_TOKEN ?? "dev-token"; // the same default as compose.yaml
  return {
    target: env.GATEWAY_URL ?? "http://localhost:8000",
    configure: (proxy: import("vite").HttpProxy.ProxyServer) => {
      proxy.on("proxyReq", (toGateway, request) => {
        // Another site open in the same browser must not get to use the token.
        const from = request.headers["sec-fetch-site"];
        if (from === "same-origin" || from === "none") {
          toGateway.setHeader("Authorization", `Bearer ${token}`);
        }
      });
    },
  };
}
