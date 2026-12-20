import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { viteEnvs } from "vite-envs";
import { tanstackRouter } from "@tanstack/router-plugin/vite";
import { oidcSpa } from "oidc-spa/vite-plugin";

// Vite answers 403 to an unknown Host header. Behind the Onyxia ingress (custom port), list the
// service's domain here, e.g. DEV_ALLOWED_HOSTS=.lab.example.org (leading dot: every subdomain).
const allowedHosts = (process.env.DEV_ALLOWED_HOSTS ?? "")
    .split(",")
    .map(host => host.trim())
    .filter(Boolean);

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
        allowedHosts: allowedHosts.length > 0 ? allowedHosts : undefined,
        // `make dev`: the API runs in the same pod; same-origin calls avoid CORS.
        proxy: {
            "/api": process.env.API_PROXY_TARGET ?? "http://localhost:8000"
        }
    }
});
