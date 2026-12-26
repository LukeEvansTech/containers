FROM python:3.15-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b AS builder

# Change a version and its two checksums together, or the build stops.
# kubectl: https://dl.k8s.io/release/<version>/bin/linux/<arch>/kubectl.sha256
ARG KUBECTL_VERSION=v1.32.0
ARG KUBECTL_SHA256_AMD64=646d58f6d98ee670a71d9cdffbf6625aeea2849d567f214bc43a35f8ccb7bf70
ARG KUBECTL_SHA256_ARM64=ba4004f98f3d3a7b7d2954ff0a424caa2c2b06b78c17b1dccf2acc76a311a896
# apc-p15-tool: "digest" of each linux archive, from
# gh api repos/gregtwallace/apc-p15-tool/releases/tags/<version>
ARG APC_TOOL_VERSION=v1.3.3
ARG APC_TOOL_SHA256_AMD64=53f6affa2928d3d9bdb8feec704f475732a8e6b9d2711941ef3a9831528e369e
ARG APC_TOOL_SHA256_ARM64=bcc11ce722e680113594720b8ea20ec480760df4d9ec8f306946c549d7a578d1
ARG TARGETARCH=amd64

WORKDIR /downloads

# Download kubectl
RUN case "${TARGETARCH}" in \
        amd64) sha256="${KUBECTL_SHA256_AMD64}" ;; \
        arm64) sha256="${KUBECTL_SHA256_ARM64}" ;; \
        *) echo "no kubectl checksum for ${TARGETARCH}" >&2; exit 1 ;; \
    esac && \
    wget -q -O kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${TARGETARCH}/kubectl" && \
    printf '%s  %s\n' "${sha256}" kubectl > kubectl.sha256 && \
    sha256sum -c kubectl.sha256 && \
    chmod +x kubectl

# Download apc-p15-tool
RUN case "${TARGETARCH}" in \
        amd64) sha256="${APC_TOOL_SHA256_AMD64}" ;; \
        arm64) sha256="${APC_TOOL_SHA256_ARM64}" ;; \
        *) echo "no apc-p15-tool checksum for ${TARGETARCH}" >&2; exit 1 ;; \
    esac && \
    wget -q -O apc-p15-tool.tar.gz "https://github.com/gregtwallace/apc-p15-tool/releases/download/${APC_TOOL_VERSION}/apc-p15-tool-${APC_TOOL_VERSION}_linux_${TARGETARCH}.tar.gz" && \
    printf '%s  %s\n' "${sha256}" apc-p15-tool.tar.gz > apc-p15-tool.sha256 && \
    sha256sum -c apc-p15-tool.sha256 && \
    tar -xzf apc-p15-tool.tar.gz && \
    chmod +x apc-p15-tool

# Final runtime image
FROM python:3.15-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b

LABEL org.opencontainers.image.source="https://github.com/LukeEvansTech/containers"
LABEL org.opencontainers.image.description="APC NMC Certificate Deployment Tool for Cert Warden"
LABEL org.opencontainers.image.licenses="GPL-2.0"

# Install runtime dependencies
RUN apk add --no-cache \
    openssh-client \
    ca-certificates \
    && rm -rf /var/cache/apk/*

# Copy binaries from builder
COPY --from=builder /downloads/kubectl /usr/local/bin/kubectl
COPY --from=builder /downloads/apc-p15-tool /usr/local/bin/apc-p15-tool

# Create app directory and set permissions for nobody user (65534:65534)
RUN mkdir -p /app/scripts && \
    chown -R nobody:nobody /app

# Copy application
COPY apc_updater.py /app/scripts/apc_updater.py
RUN chmod +x /app/scripts/apc_updater.py && \
    chown nobody:nobody /app/scripts/apc_updater.py

# Switch to non-root nobody user
USER nobody

WORKDIR /app

# Verify installations
RUN kubectl version --client && \
    apc-p15-tool version || echo "apc-p15-tool installed" && \
    python3 -c "import sys; print(f'Python {sys.version}')"

# CLI tool — runs to completion, no long-running service to health-check.
HEALTHCHECK NONE

# Default command
CMD ["/bin/sh"]
