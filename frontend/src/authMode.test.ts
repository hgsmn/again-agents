import { describe, expect, it } from "vitest";
import { parseAuthMode, parseDevIdentity } from "./authMode";

describe("parseAuthMode", () => {
    it("is dev only when explicitly requested", () => {
        expect(parseAuthMode({ VITE_AUTH_MODE: "dev" })).toBe("dev");
        expect(parseAuthMode({ VITE_AUTH_MODE: "oidc" })).toBe("oidc");
        expect(parseAuthMode({ VITE_AUTH_MODE: "Dev-mode" })).toBe("oidc");
        expect(parseAuthMode({})).toBe("oidc");
    });
});

describe("parseDevIdentity", () => {
    it("falls back to the backend defaults", () => {
        expect(parseDevIdentity({})).toEqual({
            user: "dev-user",
            groups: ["equipe-demo"],
            isAdmin: false
        });
    });

    it("trims and drops empty groups", () => {
        const identity = parseDevIdentity({
            VITE_DEV_USER: " alice ",
            VITE_DEV_GROUPS: " equipe-a, ,equipe-b ,",
            VITE_DEV_ADMIN: "TRUE"
        });
        expect(identity).toEqual({ user: "alice", groups: ["equipe-a", "equipe-b"], isAdmin: true });
    });

    it("allows no group at all", () => {
        expect(parseDevIdentity({ VITE_DEV_GROUPS: "" }).groups).toEqual([]);
    });
});
