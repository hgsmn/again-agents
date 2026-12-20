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
    RunStatus: {
        creating: "création",
        running: "en cours",
        succeeded: "réussie",
        failed: "échouée",
        lost: "perdue",
        timeout: "délai dépassé",
        deleted: "supprimée"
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
    Board: {
        "move task": ({ task }) => `Déplacer la tâche ${task}`,
        "cancel confirm": ({ task }) =>
            `Annuler la tâche ${task} ? Son exécution en cours sera arrêtée.`,
        "refresh failed": ({ message }) =>
            `Rafraîchissement impossible, affichage des dernières données. ${message}`,
        loading: "Chargement des tâches…",
        error: "Impossible de charger les tâches",
        "new task": "Nouvelle tâche",
        cancelled: ({ count }) => `Annulées (${count})`,
        instructions:
            "Pour déplacer une tâche, appuyez sur espace, déplacez-la avec les flèches, puis appuyez de nouveau sur espace pour la déposer, ou sur Échap pour annuler.",
        "announce start": ({ task }) => `Tâche ${task} saisie.`,
        "announce over": ({ task, column }) => `Tâche ${task} au-dessus de la colonne ${column}.`,
        "announce end": ({ task }) => `Tâche ${task} déposée.`,
        "announce cancel": ({ task }) => `Déplacement de la tâche ${task} annulé.`
    },
    TaskCard: {
        issue: ({ number }) => `Issue GitHub #${number}`,
        "pull request": ({ number }) => `PR #${number}`,
        attempts: ({ count }) => (count === 1 ? "1 tentative" : `${count} tentatives`),
        "activity starting": "démarre",
        "activity working": "travaille",
        "activity waiting_review": "attend la revue",
        "activity blocked": "bloqué"
    },
    NewTaskDialog: {
        "dialog title": "Nouvelle tâche",
        title: "Titre",
        "title missing": "Le titre est obligatoire.",
        description: "Description",
        "description hint": "Markdown. Ce que l'agent doit faire, et comment vérifier le résultat.",
        repository: "Dépôt",
        "repository missing": "Choisissez un dépôt.",
        "no repository": "Ce projet n'a pas encore de dépôt : ajoutez-en un avant de créer une tâche.",
        role: "Rôle de l'agent",
        "role hint": "Minuscules, chiffres et tirets (par exemple worker).",
        "role invalid": "Rôle invalide : minuscules, chiffres et tirets, 40 caractères au plus.",
        error: "La création a échoué.",
        cancel: "Annuler",
        submit: "Créer la tâche"
    },
    RelaunchDialog: {
        title: ({ number }) => `Relancer la tâche #${number}`,
        "feedback required": "Retour pour l'agent (obligatoire)",
        "feedback optional": "Retour pour l'agent (facultatif)",
        "feedback hint":
            "Ce qui ne va pas et ce qu'il faut changer : l'agent le reçoit dans son prompt.",
        "feedback missing": "Un retour est obligatoire pour relancer une tâche en review.",
        error: "La relance a échoué.",
        cancel: "Annuler",
        submit: "Relancer"
    },
    TaskDetailPanel: {
        close: "Fermer",
        loading: "Chargement…",
        error: "Impossible de charger la tâche.",
        "not found": "Tâche introuvable.",
        relaunch: "Relancer",
        "cancel task": "Annuler la tâche",
        "cancel confirm": ({ number }) =>
            `Annuler la tâche #${number} ? Son exécution en cours sera arrêtée.`,
        repository: "Dépôt",
        branch: "Branche",
        attempts: "Tentatives",
        issue: "Issue GitHub",
        "pull request": "Pull request",
        feedback: "Dernier retour",
        description: "Description",
        "no description": "Pas de description.",
        runs: "Exécutions",
        "no runs": "Aucune exécution pour l'instant.",
        attempt: ({ attempt }) => `Tentative ${attempt}`,
        history: "Historique",
        "no events": "Aucun événement.",
        "event created": "Création",
        "event status_changed": "Changement d'état",
        "event run_started": "Exécution démarrée",
        "event run_ended": "Exécution terminée",
        "event pr_opened": "PR ouverte",
        "event pr_merged": "PR fusionnée",
        "event pr_closed": "PR fermée",
        "event comment": "Commentaire",
        "event github_synced": "Synchronisé avec GitHub",
        "detail reason": "Raison",
        "detail feedback": "Retour",
        "detail attempt": "Tentative",
        "detail run status": "Statut",
        "detail pull request": "PR",
        "detail detail": "Détail"
    },
    CavePage: {
        title: "Caverne des agents"
    },
    CaveView: {
        demo: "Démo",
        count: ({ count }) =>
            count === 0
                ? "Aucun agent au travail"
                : count === 1
                  ? "1 agent au travail"
                  : `${count} agents au travail`,
        list: ({ count }) => `Liste des agents (${count})`,
        empty: "Personne dans la caverne pour l'instant.",
        loading: "Chargement de la caverne…",
        "refresh failed": ({ message }) =>
            `Rafraîchissement impossible, affichage des dernières données. ${message}`,
        unavailable:
            "Votre navigateur ne peut pas afficher la caverne (WebGL indisponible). La liste des agents ci-dessous reste à jour.",
        project: ({ project }) => `Projet : ${project}`,
        duration: ({ duration }) => `Depuis ${duration}`,
        "activity starting": "arrive",
        "activity working": "creuse",
        "activity waiting_review": "attend la revue",
        "activity blocked": "bloqué"
    },
    MemoryKind: {
        convention: "Convention",
        pitfall: "Piège",
        decision: "Décision",
        episode: "Épisode",
        note: "Note"
    },
    MemoryStatus: {
        proposed: "Proposée",
        approved: "Approuvée",
        archived: "Archivée"
    },
    MemorySource: {
        agent: "agent",
        orchestrator: "orchestrateur",
        human: "humain"
    },
    MemoryScreen: {
        "new entry": "Nouvelle entrée",
        filters: "Filtrer la mémoire",
        status: "Statut",
        kind: "Type",
        "all kinds": "Tous les types",
        search: "Rechercher",
        loading: "Chargement de la mémoire…",
        error: "Impossible de charger la mémoire",
        empty: "Aucune entrée pour ces filtres.",
        entries: "Entrées de mémoire"
    },
    EntryCard: {
        "team scope": "Équipe",
        tags: "Tags",
        source: ({ source, author, date }) => `Écrite par ${source} (${author}) le ${date}`,
        "source task": "tâche d'origine",
        "source task elsewhere": "tâche d'un autre projet",
        "approved by": ({ author, date }) => `approuvée par ${author} le ${date}`,
        approve: "Approuver",
        "edit and approve": "Modifier puis approuver",
        edit: "Modifier",
        promote: "Promouvoir à l'équipe",
        "promote confirm":
            "Promouvoir cette entrée à l'équipe ? Elle sera visible par tous les projets de l'équipe et ne pourra pas redescendre au projet.",
        archive: "Archiver",
        "archive confirm":
            "Archiver cette entrée ? Les agents ne la verront plus (elle peut être restaurée).",
        restore: "Restaurer"
    },
    EntryDialog: {
        "create title": "Nouvelle entrée de mémoire",
        "edit title": "Modifier l'entrée",
        "edit and approve title": "Modifier puis approuver",
        kind: "Type",
        title: "Titre",
        "title missing": "Le titre est obligatoire.",
        "title too long": "200 caractères au plus.",
        content: "Contenu",
        "content hint": "Markdown. Ce qu'un agent doit savoir, sans secret ni donnée personnelle.",
        "content too long": "8 000 caractères au plus.",
        tags: "Tags",
        "tags hint":
            "Séparés par des virgules : minuscules, chiffres et tirets (par exemple python, ci).",
        "tags invalid": "Tag invalide : minuscules, chiffres et tirets, 30 caractères au plus.",
        "tags too many": "10 tags au plus.",
        cancel: "Annuler",
        save: "Enregistrer",
        "save and approve": "Enregistrer et approuver"
    },
    MemoryError: {
        secret_detected:
            "Refusé : le texte ressemble à un secret (clé, jeton, mot de passe). Retirez-le avant d'enregistrer.",
        invalid_memory_change:
            "Cette entrée a changé entre-temps : la liste est rechargée, réessayez si besoin.",
        validation_error: "L'entrée dépasse les limites (titre, contenu ou tags).",
        fallback: "L'opération a échoué."
    },
    ProposedBadge: {
        label: ({ count }) =>
            count === 1 ? "1 proposition à valider" : `${count} propositions à valider`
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
