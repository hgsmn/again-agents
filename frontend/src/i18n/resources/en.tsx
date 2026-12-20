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
    RunStatus: {
        creating: "creating",
        running: "running",
        succeeded: "succeeded",
        failed: "failed",
        lost: "lost",
        timeout: "timed out",
        deleted: "deleted"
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
    Board: {
        "move task": ({ task }) => `Move task ${task}`,
        "cancel confirm": ({ task }) => `Cancel task ${task}? Its running execution will be stopped.`,
        "refresh failed": ({ message }) => `Refresh failed, showing the last data. ${message}`,
        loading: "Loading tasks…",
        error: "Could not load tasks",
        "new task": "New task",
        cancelled: ({ count }) => `Cancelled (${count})`,
        instructions:
            "To move a task, press space, move it with the arrow keys, then press space again to drop it, or Escape to cancel.",
        "announce start": ({ task }) => `Picked up task ${task}.`,
        "announce over": ({ task, column }) => `Task ${task} is over column ${column}.`,
        "announce end": ({ task }) => `Task ${task} dropped.`,
        "announce cancel": ({ task }) => `Moving task ${task} was cancelled.`
    },
    TaskCard: {
        issue: ({ number }) => `GitHub issue #${number}`,
        "pull request": ({ number }) => `PR #${number}`,
        attempts: ({ count }) => (count === 1 ? "1 attempt" : `${count} attempts`),
        "activity starting": "starting",
        "activity working": "working",
        "activity waiting_review": "waiting for review",
        "activity blocked": "blocked"
    },
    NewTaskDialog: {
        "dialog title": "New task",
        title: "Title",
        "title missing": "The title is required.",
        description: "Description",
        "description hint": "Markdown. What the agent must do, and how to check the result.",
        repository: "Repository",
        "repository missing": "Choose a repository.",
        "no repository": "This project has no repository yet: add one before creating a task.",
        role: "Agent role",
        "role hint": "Lowercase letters, digits and dashes (for example worker).",
        "role invalid": "Invalid role: lowercase letters, digits and dashes, at most 40 characters.",
        error: "Creation failed.",
        cancel: "Cancel",
        submit: "Create task"
    },
    RelaunchDialog: {
        title: ({ number }) => `Relaunch task #${number}`,
        "feedback required": "Feedback for the agent (required)",
        "feedback optional": "Feedback for the agent (optional)",
        "feedback hint": "What is wrong and what to change: the agent gets it in its prompt.",
        "feedback missing": "Feedback is required to relaunch a task in review.",
        error: "Relaunch failed.",
        cancel: "Cancel",
        submit: "Relaunch"
    },
    TaskDetailPanel: {
        close: "Close",
        loading: "Loading…",
        error: "Could not load the task.",
        "not found": "Task not found.",
        relaunch: "Relaunch",
        "cancel task": "Cancel task",
        "cancel confirm": ({ number }) =>
            `Cancel task #${number}? Its running execution will be stopped.`,
        repository: "Repository",
        branch: "Branch",
        attempts: "Attempts",
        issue: "GitHub issue",
        "pull request": "Pull request",
        feedback: "Last feedback",
        description: "Description",
        "no description": "No description.",
        runs: "Runs",
        "no runs": "No run yet.",
        attempt: ({ attempt }) => `Attempt ${attempt}`,
        history: "History",
        "no events": "No event.",
        "event created": "Created",
        "event status_changed": "Status changed",
        "event run_started": "Run started",
        "event run_ended": "Run ended",
        "event pr_opened": "PR opened",
        "event pr_merged": "PR merged",
        "event pr_closed": "PR closed",
        "event comment": "Comment",
        "event github_synced": "Synced with GitHub",
        "detail reason": "Reason",
        "detail feedback": "Feedback",
        "detail attempt": "Attempt",
        "detail run status": "Status",
        "detail pull request": "PR",
        "detail detail": "Detail"
    },
    CavePage: {
        title: "Agents' cave"
    },
    CaveView: {
        demo: "Demo",
        count: ({ count }) =>
            count === 0
                ? "No agent at work"
                : count === 1
                  ? "1 agent at work"
                  : `${count} agents at work`,
        list: ({ count }) => `Agent list (${count})`,
        empty: "Nobody in the cave yet.",
        loading: "Loading the cave…",
        "refresh failed": ({ message }) => `Refresh failed, showing the last data. ${message}`,
        unavailable:
            "Your browser cannot show the cave (WebGL unavailable). The agent list below stays up to date.",
        project: ({ project }) => `Project: ${project}`,
        duration: ({ duration }) => `For ${duration}`,
        "activity starting": "arriving",
        "activity working": "digging",
        "activity waiting_review": "waiting for review",
        "activity blocked": "blocked"
    },
    MemoryKind: {
        convention: "Convention",
        pitfall: "Pitfall",
        decision: "Decision",
        episode: "Episode",
        note: "Note"
    },
    MemoryStatus: {
        proposed: "Proposed",
        approved: "Approved",
        archived: "Archived"
    },
    MemorySource: {
        agent: "agent",
        orchestrator: "orchestrator",
        human: "human"
    },
    MemoryScreen: {
        "new entry": "New entry",
        filters: "Filter the memory",
        status: "Status",
        kind: "Kind",
        "all kinds": "All kinds",
        search: "Search",
        loading: "Loading memory…",
        error: "Could not load the memory",
        empty: "No entry for these filters.",
        entries: "Memory entries"
    },
    EntryCard: {
        "team scope": "Team",
        tags: "Tags",
        source: ({ source, author, date }) => `Written by ${source} (${author}) on ${date}`,
        "source task": "source task",
        "source task elsewhere": "task of another project",
        "approved by": ({ author, date }) => `approved by ${author} on ${date}`,
        approve: "Approve",
        "edit and approve": "Edit then approve",
        edit: "Edit",
        promote: "Promote to team",
        "promote confirm":
            "Promote this entry to the team? Every project of the team will see it, and it cannot go back to the project.",
        archive: "Archive",
        "archive confirm": "Archive this entry? Agents will no longer see it (it can be restored).",
        restore: "Restore"
    },
    EntryDialog: {
        "create title": "New memory entry",
        "edit title": "Edit entry",
        "edit and approve title": "Edit then approve",
        kind: "Kind",
        title: "Title",
        "title missing": "The title is required.",
        "title too long": "At most 200 characters.",
        content: "Content",
        "content hint": "Markdown. What an agent should know, without secrets or personal data.",
        "content too long": "At most 8,000 characters.",
        tags: "Tags",
        "tags hint": "Comma separated: lowercase letters, digits and dashes (for example python, ci).",
        "tags invalid": "Invalid tag: lowercase letters, digits and dashes, at most 30 characters.",
        "tags too many": "At most 10 tags.",
        cancel: "Cancel",
        save: "Save",
        "save and approve": "Save and approve"
    },
    MemoryError: {
        secret_detected:
            "Refused: the text looks like a secret (key, token, password). Remove it before saving.",
        invalid_memory_change:
            "This entry changed in the meantime: the list is reloaded, try again if needed.",
        validation_error: "The entry exceeds the limits (title, content or tags).",
        fallback: "The operation failed."
    },
    ProposedBadge: {
        label: ({ count }) => (count === 1 ? "1 proposal to review" : `${count} proposals to review`)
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
