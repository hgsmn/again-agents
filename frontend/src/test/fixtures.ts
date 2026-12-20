import type { MeOut, ProjectOut } from "@/api";

export function makeProject(overrides: Partial<ProjectOut> = {}): ProjectOut {
    const id = overrides.id ?? "11111111-1111-4111-8111-111111111111";
    return {
        id,
        team_id: "22222222-2222-4222-8222-222222222222",
        team_slug: "equipe-demo",
        slug: "demo",
        name: "Démo",
        max_concurrent_runs: 2,
        github_sync_enabled: true,
        github_installation_id: 1,
        provisioning_status: "ready",
        provisioning_error: null,
        repositories: [
            {
                id: "33333333-3333-4333-8333-333333333333",
                full_name: "org/demo",
                github_repo_id: 42,
                default_branch: "main"
            }
        ],
        task_counts: {},
        created_at: "2026-12-01T10:00:00Z",
        updated_at: "2026-12-01T10:00:00Z",
        ...overrides
    };
}

export function makeMe(overrides: Partial<MeOut> = {}): MeOut {
    return {
        sub: "alice",
        name: "Alice Martin",
        groups: ["equipe-demo"],
        is_platform_admin: false,
        teams: [
            { id: "22222222-2222-4222-8222-222222222222", slug: "equipe-demo", name: "Équipe démo" }
        ],
        ...overrides
    };
}
