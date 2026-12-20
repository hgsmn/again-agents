export type DevIdentity = { user: string; groups: string[]; isAdmin: boolean };

export type AuthContext =
    | { mode: "dev"; identity: DevIdentity }
    | { mode: "oidc"; getAccessToken: () => Promise<string | undefined> };

/** Headers sent with every API call (SPEC §3.2): X-Dev-* in dev mode, bearer token otherwise. */
export async function authHeaders(context: AuthContext): Promise<Record<string, string>> {
    if (context.mode === "dev") {
        // Backend AUTH_MODE=dev only: identity from headers, never used with ENV=prod.
        const headers: Record<string, string> = {
            "X-Dev-User": context.identity.user,
            "X-Dev-Groups": context.identity.groups.join(",")
        };
        if (context.identity.isAdmin) {
            headers["X-Dev-Admin"] = "true";
        }
        return headers;
    }

    const accessToken = await context.getAccessToken();
    return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
}
