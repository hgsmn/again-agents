import type { MemoryEntryOut, MeOut, ProjectOut, TaskOut } from "@/api";
import { HUMAN_TRANSITIONS } from "@/components/board/boardRules";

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

export function makeTask(overrides: Partial<TaskOut> = {}): TaskOut {
    const status = overrides.status ?? "todo";
    return {
        id: "44444444-4444-4444-8444-444444444444",
        project_id: "11111111-1111-4111-8111-111111111111",
        repository_id: "33333333-3333-4333-8333-333333333333",
        repository_full_name: "org/demo",
        number: 1,
        title: "Ajouter un endpoint",
        description: "",
        role: "worker",
        status,
        position: 1,
        created_by_sub: "alice",
        created_by_kind: "human",
        github_issue_number: null,
        github_issue_url: null,
        branch_name: "agent/task-1",
        pr_number: null,
        pr_url: null,
        attempts: 0,
        feedback: null,
        allowed_transitions: [...HUMAN_TRANSITIONS[status]],
        created_at: "2026-12-01T10:00:00Z",
        updated_at: "2026-12-01T10:00:00Z",
        ...overrides
    };
}

export function makeMemoryEntry(overrides: Partial<MemoryEntryOut> = {}): MemoryEntryOut {
    return {
        id: "55555555-5555-4555-8555-555555555555",
        team_id: "22222222-2222-4222-8222-222222222222",
        project_id: "11111111-1111-4111-8111-111111111111",
        scope: "project",
        kind: "convention",
        title: "Lancer les tests avec uv",
        content: "Utiliser `uv run pytest`.",
        tags: ["python"],
        status: "approved",
        source_kind: "human",
        source_task_id: null,
        source_run_id: null,
        created_by: "alice",
        approved_by: "alice",
        approved_at: "2026-12-02T10:00:00Z",
        expires_at: null,
        created_at: "2026-12-02T10:00:00Z",
        updated_at: "2026-12-02T10:00:00Z",
        ...overrides
    };
}
