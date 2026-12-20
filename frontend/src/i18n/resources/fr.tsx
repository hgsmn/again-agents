import type { Translations } from "../types";

export const translations: Translations<"fr"> = {
    /* spell-checker: disable */
    Header: {
        "home link title": "Accueil - Agents de code",
        "service title": "Agents de code",
        "service tagline": "Kanbans, agents autonomes et mémoire partagée",
        "operator logo alt": "Insee, mesurer pour comprendre",
        "page title projects": "Projets",
        "page title cave": "Caverne"
    },
    AuthButtons: {
        login: "Se connecter",
        logout: "Se déconnecter",
        "my account": "Mon compte",
        "dev user": ({ name }) => `${name} (dev)`
    },
    Footer: {
        "operator logo alt": "Insee, mesurer pour comprendre",
        "content description": `
      Plateforme interne qui fait travailler des agents de code autonomes dans des sandboxes,
      pilotés par des kanbans synchronisés avec GitHub.
    `
    },
    AccountPage: {
        title: "Mon compte",
        identifier: ({ sub }) => `Identifiant : ${sub}`,
        teams: ({ teams }) => `Équipes : ${teams}`,
        "platform admin": "Administrateur de la plateforme",
        "dev mode": "Mode développement : identité simulée, pas de compte OIDC.",
        "manage account": "Gérer mon compte"
    },
    RootRoute: {
        "not found": "Cette page n'existe pas.",
        loading: "Chargement…",
        error: "Une erreur est survenue."
    },
    TaskStatus: {
        todo: "À faire",
        running: "En cours",
        review: "En review",
        needs_decision: "À décider",
        done: "Terminé",
        cancelled: "Annulé"
    },
    ProvisioningStatus: {
        pending: "Provisionnement en cours",
        ready: "Prêt",
        error: "Provisionnement en erreur"
    },
    ComingSoon: {
        text: "Cet écran arrive bientôt."
    },
    ProjectSelect: {
        label: "Projet",
        "all projects": "Tous les projets"
    },
    ProjectCard: {
        team: ({ team }) => `Équipe ${team}`,
        "task counts": "Tâches par état",
        "no repository": "Aucun dépôt",
        board: "Kanban",
        cave: "Caverne",
        memory: "Mémoire"
    },
    ProjectList: {
        loading: "Chargement des projets…",
        error: "Impossible de charger les projets",
        empty: "Aucun projet visible. Demandez à rejoindre une équipe ou créez un projet."
    },
    ProjectLayout: {
        loading: "Chargement du projet…",
        error: "Impossible de charger le projet",
        "not found": "Projet introuvable",
        "not found details": "Ce projet n'existe pas ou n'est pas visible par vos équipes.",
        back: "Retour aux projets",
        tabs: "Écrans du projet",
        board: "Kanban",
        cave: "Caverne",
        memory: "Mémoire"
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
