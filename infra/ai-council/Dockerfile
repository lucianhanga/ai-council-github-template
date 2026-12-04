FROM node:22-bookworm@sha256:e13726ca604184d7a91fcacab1fc09eefd642dc28e79ac34e85540dd93b78cfb

# Install system utilities during image construction.
RUN apt-get update && \
    DEBIAN_FRONTEND=noninteractive \
    apt-get install -y --no-install-recommends \
      bash ca-certificates curl git gh jq \
      python3 python3-venv ripgrep socat procps tmux \
    && rm -rf /var/lib/apt/lists/*

# Use the existing non-root node user (UID 1000).
RUN mkdir -p /opt/ai-tools /home/council && \
    chown node:node /opt/ai-tools /home/council

# Import only the vetted tool dependency manifest.
COPY --chown=node:node \
  infra/ai-council/cli-packages/package*.json \
  /opt/ai-tools/
COPY --chown=node:node \
  infra/ai-council/cao-requirements.txt \
  /opt/cao-requirements.txt

RUN python3 -m venv /opt/cao && \
    /opt/cao/bin/python -m pip install --no-cache-dir uv==0.13.12 && \
    /opt/cao/bin/uv pip install --python /opt/cao/bin/python \
      -r /opt/cao-requirements.txt && \
    chown -R node:node /opt/cao

# Preserve the tool path in login shells after /etc/profile resets PATH.
RUN printf '%s\n' 'export PATH="/opt/cao/bin:/opt/ai-tools/node_modules/.bin:$PATH"' \
    > /etc/profile.d/ai-tools.sh

USER node

ENV HOME=/home/council
ENV PATH="/opt/cao/bin:/opt/ai-tools/node_modules/.bin:${PATH}"

# Install locked versions, without root privileges.
RUN cd /opt/ai-tools && \
    npm ci --omit=dev --no-audit --no-fund && \
    npm cache clean --force

WORKDIR /workspace
