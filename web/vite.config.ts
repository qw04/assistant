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
      rolldownOptions: {
        input: ["index.html", "api-docs.html", ...(forTests ? ["gallery.html"] : [])],
      },
      // The gateway lets the browser load files only, not content written into the page.
      assetsInlineLimit: 0,
    },
    server: command === "serve" ? { proxy: { "^/(?!app(/|$))": theApi(mode) } } : {},
  };
});

/**
 * Passes everything outside /app on to the gateway. It takes changes only from the app's own
 * address, so what comes from this server's pages is passed on as coming from there. Cookies don't
 * tell ports apart: a browser signed in at the gateway is signed in here too.
 */
function theApi(mode: string) {
  const env = loadEnv(mode, "..", "");
  return {
    target: env.GATEWAY_URL ?? "http://localhost:8000",
    configure: (proxy: import("vite").HttpProxy.ProxyServer) => {
      proxy.on("proxyReq", (toGateway, request) => {
        // Another site's page keeps its own origin, and is refused.
        if (request.headers.origin === `http://${request.headers.host ?? ""}`) {
          toGateway.setHeader("Origin", env.APP_ADDRESS ?? "http://localhost:8000");
        }
      });
    },
  };
}
