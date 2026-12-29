import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { viteEnvs } from "vite-envs";
import { tanstackRouter } from "@tanstack/router-plugin/vite";
import { oidcSpa } from "oidc-spa/vite-plugin";

// https://vite.dev/config/
export default defineConfig({
    plugins: [
        tanstackRouter({
            target: "react"
        }),
        react(),
        viteEnvs({
            declarationFile: ".env"
        }),
        // No DPoP: the API validates plain Bearer tokens (SPEC §3.1).
        oidcSpa({
            browserRuntimeFreeze: { enabled: true }
        })
    ],
    resolve: {
        tsconfigPaths: true
    },
    server: {
        // `make dev`: the API runs in the same pod; same-origin calls avoid CORS.
        proxy: {
            "/api": process.env.API_PROXY_TARGET ?? "http://localhost:8000"
        }
    }
});
