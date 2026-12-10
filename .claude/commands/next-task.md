---
description: Réalise la prochaine tâche non cochée de docs/PLAN.md, de bout en bout
---

Tu travailles en autonomie : aucun humain ne répondra.

1. Relis `CLAUDE.md` (règles) puis `docs/PLAN.md`. Lis la fin de `docs/PROGRESS.md` et `docs/BLOCKERS.md` s'ils existent.
2. Choisis la première tâche non cochée dont les tâches précédentes du même jalon sont cochées
   (ou explicitement contournées dans `docs/BLOCKERS.md`).
3. Lis les sections de `docs/SPEC.md` citées par la tâche, et `docs/DECISIONS.md`.
4. Implémente la tâche avec ses tests.
5. Lance `make lint` et `make test` (et `make test-front` si `frontend/` a changé). Corrige jusqu'à ce que tout passe.
6. Demande au sous-agent `reviewer` de relire le diff de la tâche ; corrige ce qu'il signale de bloquant.
7. Coche la tâche dans `docs/PLAN.md`, ajoute une entrée datée dans `docs/PROGRESS.md`
   (fait, reste, décisions), puis `git add -A && git commit -m "T<nn>: <résumé>"`.
8. S'il reste du contexte, enchaîne sur la tâche suivante en reprenant à l'étape 2.
   Si toutes les tâches sont cochées, écris un bilan final dans `docs/PROGRESS.md` et arrête-toi.

Bloqué après 3 tentatives sérieuses sur une tâche : décris-la dans `docs/BLOCKERS.md`, commit, et passe
à la suivante qui n'en dépend pas.
