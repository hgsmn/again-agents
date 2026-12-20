import type { Translations } from "../types";

export const translations: Translations<"en"> = {
    /* spell-checker: disable */
    Header: {
        "home link title": "Home - Coding agents",
        "service title": "Coding agents",
        "service tagline": "Kanbans, autonomous agents and shared memory",
        "operator logo alt": "Insee, measure to understand",
        "page title projects": "Projects",
        "page title cave": "Cave"
    },
    AuthButtons: {
        login: "Log in",
        logout: "Log out",
        "my account": "My account",
        "dev user": ({ name }) => `${name} (dev)`
    },
    Footer: {
        "operator logo alt": "Insee, measure to understand",
        "content description": `
      Internal platform running autonomous coding agents in sandboxes,
      driven by kanbans synchronized with GitHub.
    `
    },
    AccountPage: {
        title: "My account",
        identifier: ({ sub }) => `Identifier: ${sub}`,
        teams: ({ teams }) => `Teams: ${teams}`,
        "platform admin": "Platform administrator",
        "dev mode": "Development mode: simulated identity, no OIDC account.",
        "manage account": "Manage my account"
    },
    RootRoute: {
        "not found": "This page does not exist.",
        loading: "Loading…",
        error: "An error occurred."
    },
    TaskStatus: {
        todo: "To do",
        running: "Running",
        review: "In review",
        needs_decision: "To decide",
        done: "Done",
        cancelled: "Cancelled"
    },
    ProvisioningStatus: {
        pending: "Provisioning",
        ready: "Ready",
        error: "Provisioning failed"
    },
    ComingSoon: {
        text: "This screen is coming soon."
    },
    ProjectSelect: {
        label: "Project",
        "all projects": "All projects"
    },
    ProjectCard: {
        team: ({ team }) => `Team ${team}`,
        "task counts": "Tasks by state",
        "no repository": "No repository",
        board: "Board",
        cave: "Cave",
        memory: "Memory"
    },
    ProjectList: {
        loading: "Loading projects…",
        error: "Could not load projects",
        empty: "No visible project. Ask to join a team or create a project."
    },
    ProjectLayout: {
        loading: "Loading project…",
        error: "Could not load the project",
        "not found": "Project not found",
        "not found details": "This project does not exist or is not visible to your teams.",
        back: "Back to projects",
        tabs: "Project screens",
        board: "Board",
        cave: "Cave",
        memory: "Memory"
    },
    HomePage: {
        title: "Projects"
    },
    AutoLogoutWarningOverlay: {
        "paragrah still there": "Are you still there?",
        "paragrah will be logged out": ({ secondsLeft }) =>
            `You will be logged out in ${secondsLeft} seconds.`
    }
    /* spell-checker: enable */
};
