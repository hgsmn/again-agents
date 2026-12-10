# Prompt de lancement (session interactive)

À coller dans Claude Code si tu préfères une seule longue session interactive plutôt que
`scripts/overnight.sh`. Lance d'abord `claude --permission-mode acceptEdits` à la racine du dépôt.

---

Tu vas développer la V1 de la plateforme décrite dans ce dépôt, en autonomie complète
pendant la nuit : personne ne répondra à tes questions.

1. Lis `CLAUDE.md`, puis `docs/ARCHITECTURE.md`, `docs/SPEC.md`, `docs/DECISIONS.md`,
   `docs/TESTING.md` et `docs/PLAN.md`.
2. Déroule `docs/PLAN.md` tâche par tâche, dans l'ordre, en suivant la boucle de travail de `CLAUDE.md`
   (tests verts, relecture par le sous-agent `reviewer`, case cochée, `PROGRESS.md`, un commit par tâche).
3. Priorité : M0 à M8 (plateforme complète dans le pod Onyxia avec le runtime fake : kanban, mémoire partagée,
   vue jeu, synchro GitHub testée). Continue avec M9 et M10 s'il te reste du temps.
   Rappel : pas de Docker ; PostgreSQL via CloudNativePG dans le namespace (`make db-up`).
4. Quand ton contexte devient chargé, termine la tâche en cours, commit, et lance `/compact` avant de continuer.
5. Ne t'arrête pas sur un blocage : `docs/BLOCKERS.md`, puis tâche suivante.
6. À la fin, écris un bilan dans `docs/PROGRESS.md` : ce qui marche, comment le lancer sur Onyxia (`make dev`),
   ce qui reste, les blocages et les décisions à valider.
