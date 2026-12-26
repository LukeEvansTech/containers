FROM alpine:3.25@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e AS builder

# Change a version and its two checksums together, or the build stops.
# kubectl: https://dl.k8s.io/release/<version>/bin/linux/<arch>/kubectl.sha256
ARG KUBECTL_VERSION=v1.32.0
ARG KUBECTL_SHA256_AMD64=646d58f6d98ee670a71d9cdffbf6625aeea2849d567f214bc43a35f8ccb7bf70
ARG KUBECTL_SHA256_ARM64=ba4004f98f3d3a7b7d2954ff0a424caa2c2b06b78c17b1dccf2acc76a311a896
# brother-cert: "digest" of each linux archive, from
# gh api repos/gregtwallace/brother-cert/releases/tags/<version>
ARG BROTHER_CERT_VERSION=v0.3.0
ARG BROTHER_CERT_SHA256_AMD64=d5af5caf66dacf3d1db676f07c1328069e23710abd9f39164e0bce3bdd6c51e1
ARG BROTHER_CERT_SHA256_ARM64=96eff64ebde94f31009d7f386da29e5ae1b2446348cd184a089234402e3e2190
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

# Download brother-cert
RUN case "${TARGETARCH}" in \
        amd64) sha256="${BROTHER_CERT_SHA256_AMD64}" ;; \
        arm64) sha256="${BROTHER_CERT_SHA256_ARM64}" ;; \
        *) echo "no brother-cert checksum for ${TARGETARCH}" >&2; exit 1 ;; \
    esac && \
    wget -q -O brother-cert.tar.gz "https://github.com/gregtwallace/brother-cert/releases/download/${BROTHER_CERT_VERSION}/brother-cert-${BROTHER_CERT_VERSION}_linux_${TARGETARCH}.tar.gz" && \
    printf '%s  %s\n' "${sha256}" brother-cert.tar.gz > brother-cert.sha256 && \
    sha256sum -c brother-cert.sha256 && \
    tar -xzf brother-cert.tar.gz && \
    chmod +x brother-cert

# Final runtime image
FROM alpine:3.25@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e

LABEL org.opencontainers.image.source="https://github.com/LukeEvansTech/containers"
LABEL org.opencontainers.image.description="Brother Printer Certificate Deployment Tool for Cert Warden"
LABEL org.opencontainers.image.licenses="GPL-2.0"

# Install runtime dependencies
RUN apk add --no-cache \
    ca-certificates \
    && rm -rf /var/cache/apk/*

# Copy binaries from builder
COPY --from=builder /downloads/kubectl /usr/local/bin/kubectl
COPY --from=builder /downloads/brother-cert /usr/local/bin/brother-cert

# Create app directory and set permissions for nobody user (65534:65534)
RUN mkdir -p /app && \
    chown -R nobody:nobody /app

# Switch to non-root nobody user
USER nobody

WORKDIR /app

# Verify installations
RUN kubectl version --client && \
    brother-cert --version || echo "brother-cert installed"

# CLI tool — runs to completion, no long-running service to health-check.
HEALTHCHECK NONE

# Default command
CMD ["/bin/sh"]
