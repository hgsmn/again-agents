import type { Translations } from "../types";

export const translations: Translations<"en"> = {
    /* spell-checker: disable */
    Header: {
        "home link title": "Home - Coding agents",
        "service title": "Coding agents",
        "service tagline": "Kanbans, autonomous agents and shared memory",
        "operator logo alt": "Insee, measure to understand",
        "page title projects": "Projects"
    },
    AuthButtons: {
        login: "Log in",
        logout: "Log out",
        "my account": "My account"
    },
    Footer: {
        "operator logo alt": "Insee, measure to understand",
        "content description": `
      Internal platform running autonomous coding agents in sandboxes,
      driven by kanbans synchronized with GitHub.
    `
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
