import type { DevIdentity } from "@/api/authHeaders";

type AuthEnv = {
    VITE_AUTH_MODE?: string;
    VITE_DEV_USER?: string;
    VITE_DEV_GROUPS?: string;
    VITE_DEV_ADMIN?: string;
};

/** `VITE_AUTH_MODE=dev`: no OIDC, the API trusts the X-Dev-* headers (backend AUTH_MODE=dev only). */
export function parseAuthMode(env: AuthEnv): "oidc" | "dev" {
    return env.VITE_AUTH_MODE?.trim() === "dev" ? "dev" : "oidc";
}

export function parseDevIdentity(env: AuthEnv): DevIdentity {
    return {
        user: env.VITE_DEV_USER?.trim() || "dev-user",
        groups: (env.VITE_DEV_GROUPS ?? "equipe-demo")
            .split(",")
            .map(group => group.trim())
            .filter(Boolean),
        isAdmin: env.VITE_DEV_ADMIN?.trim().toLowerCase() === "true"
    };
}

export const authMode = parseAuthMode(import.meta.env);

export const devIdentity = parseDevIdentity(import.meta.env);
