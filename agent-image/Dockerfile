# Agent image run inside an OpenShell sandbox (SPEC §6.3). Built by CI only (no Docker on Onyxia).
# No secret is baked in: credentials are placeholders injected by OpenShell providers at run time.
ARG NODE_VERSION=22
FROM node:${NODE_VERSION}-bookworm-slim

# Pinned CLI version: bump deliberately, the run script depends on its flags.
ARG CLAUDE_CODE_VERSION=2.1.352

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# git, curl, python3 and gh (from GitHub's apt repository, signed key checked by apt).
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git python3 gnupg \
 && install -d -m 0755 /etc/apt/keyrings \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
      -o /etc/apt/keyrings/githubcli-archive-keyring.gpg \
 && chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends gh \
 && apt-get purge -y gnupg && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

# Claude Code runs on /usr/local/bin/node, one of the binaries allowed by the sandbox policy.
RUN npm install -g --no-fund --no-audit "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
 && npm cache clean --force

# OpenShell on Kubernetes runs the workload as 1000:1000 by default, whatever USER says, and mounts
# the only writable workspace on /sandbox. The base image's `node` account already has these ids: it
# is renamed to `sandbox`, the name used by policies/worker.yaml.j2. No secret here: 0755 is fine.
RUN groupmod --new-name sandbox node \
 && usermod --login sandbox --home /sandbox --shell /bin/bash node \
 && install -d -o sandbox -g sandbox -m 0755 /sandbox

COPY --chmod=0755 run.sh /opt/agent/run.sh

USER sandbox
WORKDIR /sandbox
ENV HOME=/sandbox \
    DISABLE_AUTOUPDATER=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1

ENTRYPOINT ["/opt/agent/run.sh"]
