#!/usr/bin/env bash
# Agent runner (SPEC §6.3): clone the repository, prepare the task branch, declare the MCP servers,
# run the coding agent non-interactively, and exit with the agent's exit code.
#
# Inputs (environment, set by the orchestrator): TASK_PROMPT, TASK_ID, REPO_FULL_NAME, BRANCH_NAME,
# DEFAULT_BRANCH, LLM_BASE_URL, LLM_MODEL, MEMORY_MCP_URL, MCP_URL (only when MCPoral is wired).
# Credentials (placeholders injected by OpenShell providers, swapped by its proxy on the wire):
# LLM_API_KEY, MEMORY_TOKEN, MCP_TOKEN, GH_TOKEN. They are never printed.
set -euo pipefail

log() { printf '[agent-runner] %s\n' "$*" >&2; }
fail() { log "error: $*"; exit 2; }

for name in TASK_PROMPT TASK_ID REPO_FULL_NAME BRANCH_NAME DEFAULT_BRANCH LLM_BASE_URL \
            LLM_API_KEY MEMORY_MCP_URL MEMORY_TOKEN; do
  [[ -n "${!name:-}" ]] || fail "missing environment variable ${name}"
done
[[ "${REPO_FULL_NAME}" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || fail "invalid REPO_FULL_NAME"
[[ "${REPO_FULL_NAME}" != *..* ]] || fail "invalid REPO_FULL_NAME"
git check-ref-format --branch "${BRANCH_NAME}" >/dev/null 2>&1 || fail "invalid BRANCH_NAME"
git check-ref-format --branch "${DEFAULT_BRANCH}" >/dev/null 2>&1 || fail "invalid DEFAULT_BRANCH"
[[ "${BRANCH_NAME}" != "${DEFAULT_BRANCH}" ]] || fail "BRANCH_NAME must not be the default branch"

GIT_HOST="${GIT_HOST:-github.com}"
[[ "${GIT_HOST}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || fail "invalid GIT_HOST"
WORKDIR="${AGENT_WORKDIR:-/workspace}"
CLAUDE_BIN="${CLAUDE_BIN:-claude}"

# --- git identity and credentials -------------------------------------------------------------
git config --global user.name "${GIT_AUTHOR_NAME:-agents-platform[bot]}"
git config --global user.email "${GIT_AUTHOR_EMAIL:-agents-platform@users.noreply.github.com}"
if [[ -z "${GH_TOKEN:-}" && -n "${GITHUB_TOKEN:-}" ]]; then
  export GH_TOKEN="${GITHUB_TOKEN}"
fi
if [[ -n "${GH_TOKEN:-}" ]]; then
  # git asks gh for credentials; gh reads GH_TOKEN (github.com) or GH_ENTERPRISE_TOKEN (GHES).
  if [[ "${GIT_HOST}" != "github.com" ]]; then
    export GH_ENTERPRISE_TOKEN="${GH_TOKEN}"
  fi
  gh auth setup-git --hostname "${GIT_HOST}" >/dev/null
fi

# --- repository and task branch ---------------------------------------------------------------
mkdir -p "${WORKDIR}"
cd "${WORKDIR}"
rm -rf repo
log "cloning ${REPO_FULL_NAME} (${DEFAULT_BRANCH})"
git clone --quiet --branch "${DEFAULT_BRANCH}" "https://${GIT_HOST}/${REPO_FULL_NAME}.git" repo
cd repo
remote_status=0
git ls-remote --exit-code --heads origin "${BRANCH_NAME}" >/dev/null || remote_status=$?
if [[ "${remote_status}" -eq 0 ]]; then
  # Relaunch (attempt > 1): continue from the branch pushed by the previous attempt.
  log "resuming existing branch ${BRANCH_NAME}"
  git fetch --quiet origin "${BRANCH_NAME}"
  git checkout --quiet -B "${BRANCH_NAME}" FETCH_HEAD
elif [[ "${remote_status}" -eq 2 ]]; then
  git checkout --quiet -b "${BRANCH_NAME}"
else
  fail "cannot query the remote branches (git ls-remote exited with ${remote_status})"
fi

# --- MCP servers (names referenced by the prompt) ---------------------------------------------
"${CLAUDE_BIN}" mcp add --scope user --transport http project-memory "${MEMORY_MCP_URL}" \
  --header "Authorization: Bearer ${MEMORY_TOKEN}" >/dev/null
if [[ -n "${MCP_URL:-}" ]]; then
  if [[ -n "${MCP_TOKEN:-}" ]]; then
    "${CLAUDE_BIN}" mcp add --scope user --transport http tools "${MCP_URL}" \
      --header "Authorization: Bearer ${MCP_TOKEN}" >/dev/null
  else
    "${CLAUDE_BIN}" mcp add --scope user --transport http tools "${MCP_URL}" >/dev/null
  fi
fi

# --- agent ------------------------------------------------------------------------------------
# All model traffic goes to LiteLLM (D2). The sandbox policy is the security boundary, so the
# agent runs without interactive permission prompts.
export ANTHROPIC_BASE_URL="${LLM_BASE_URL}"
export ANTHROPIC_AUTH_TOKEN="${LLM_API_KEY}"
if [[ -n "${LLM_MODEL:-}" ]]; then
  export ANTHROPIC_MODEL="${LLM_MODEL}"
fi
export DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1

log "starting agent for task ${TASK_ID}"
status=0
# The prompt goes on stdin: a prompt starting with `-` can never be read as an option.
printf '%s' "${TASK_PROMPT}" | "${CLAUDE_BIN}" -p \
  --dangerously-skip-permissions \
  --output-format stream-json --verbose || status=$?
log "agent exited with status ${status}"
exit "${status}"
