import { describe, expect, it } from "vitest";
import { authHeaders } from "./authHeaders";

describe("authHeaders", () => {
    it("sends the dev identity headers in dev mode", async () => {
        const headers = await authHeaders({
            mode: "dev",
            identity: { user: "alice", groups: ["equipe-a", "equipe-b"], isAdmin: false }
        });
        expect(headers).toEqual({ "X-Dev-User": "alice", "X-Dev-Groups": "equipe-a,equipe-b" });
    });

    it("adds X-Dev-Admin only for admins", async () => {
        const headers = await authHeaders({
            mode: "dev",
            identity: { user: "root", groups: [], isAdmin: true }
        });
        expect(headers["X-Dev-Admin"]).toBe("true");
        expect(headers["X-Dev-Groups"]).toBe("");
    });

    it("sends a bearer token in oidc mode", async () => {
        const headers = await authHeaders({ mode: "oidc", getAccessToken: async () => "tok" });
        expect(headers).toEqual({ Authorization: "Bearer tok" });
    });

    it("sends nothing when the user is not logged in", async () => {
        const headers = await authHeaders({ mode: "oidc", getAccessToken: async () => undefined });
        expect(headers).toEqual({});
    });
});
