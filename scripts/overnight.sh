#!/usr/bin/env bash
# Lance Claude Code en boucle sur docs/PLAN.md jusqu'à ce que toutes les tâches soient cochées
# ou que le nombre maximal de sessions soit atteint.
# Chaque session repart d'un contexte neuf : l'état vit dans PLAN.md, PROGRESS.md et Git.
#
# Usage : scripts/overnight.sh [nombre_max_de_sessions]   (défaut : 30)

set -euo pipefail

MAX_SESSIONS="${1:-30}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG_DIR="$ROOT/logs/overnight"
mkdir -p "$LOG_DIR"
cd "$ROOT"

# Corps de la commande /next-task, sans son en-tête YAML.
PROMPT="$(awk 'BEGIN{h=0} /^---$/{h++; next} h>=2' .claude/commands/next-task.md)"

remaining() {
  grep -c '^- \[ \] \*\*T' docs/PLAN.md || true
}

for i in $(seq 1 "$MAX_SESSIONS"); do
  left="$(remaining)"
  if [ "$left" -eq 0 ]; then
    echo "Toutes les tâches sont cochées. Fin."
    break
  fi

  stamp="$(date +%Y%m%d-%H%M%S)"
  echo "[$stamp] Session $i/$MAX_SESSIONS — $left tâche(s) restante(s)"

  # --permission-mode acceptEdits : les éditions de fichiers passent sans confirmation ;
  # les commandes shell sont limitées à la liste autorisée de .claude/settings.json.
  claude -p "$PROMPT" \
    --permission-mode acceptEdits \
    --output-format text \
    > "$LOG_DIR/session-$stamp.log" 2>&1 || echo "  session $i terminée avec une erreur (voir le log)"

  after="$(remaining)"
  if [ "$after" -eq "$left" ]; then
    stuck="${stuck:-0}"; stuck=$((stuck + 1))
    echo "  aucune tâche cochée pendant cette session ($stuck d'affilée)"
    if [ "$stuck" -ge 3 ]; then
      echo "Trois sessions sans progrès : arrêt. Voir docs/BLOCKERS.md et les logs."
      break
    fi
  else
    stuck=0
  fi
done

echo
echo "Bilan : $(remaining) tâche(s) non cochée(s). Journal : docs/PROGRESS.md, logs : $LOG_DIR"
git --no-pager log --oneline | head -40
