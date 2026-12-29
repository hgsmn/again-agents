import type { Translations } from "../types";

export const translations: Translations<"fr"> = {
    /* spell-checker: disable */
    Header: {
        "home link title": "Accueil - Agents de code",
        "service title": "Agents de code",
        "service tagline": "Kanbans, agents autonomes et mémoire partagée",
        "operator logo alt": "Insee, mesurer pour comprendre",
        "page title projects": "Projets"
    },
    AuthButtons: {
        login: "Se connecter",
        logout: "Se déconnecter",
        "my account": "Mon compte"
    },
    Footer: {
        "operator logo alt": "Insee, mesurer pour comprendre",
        "content description": `
      Plateforme interne qui fait travailler des agents de code autonomes dans des sandboxes,
      pilotés par des kanbans synchronisés avec GitHub.
    `
    },
    HomePage: {
        title: "Projets"
    },
    AutoLogoutWarningOverlay: {
        "paragrah still there": "Êtes-vous toujours là ?",
        "paragrah will be logged out": ({ secondsLeft }) =>
            `Vous serez déconnecté dans ${secondsLeft} secondes.`
    }
    /* spell-checker: enable */
};
