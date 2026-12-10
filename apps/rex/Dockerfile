# The published image tag comes from apps/rex/VERSION, which the build passes in as
# REX_VERSION. A Renovate custom manager tracks it against the Rex apt repository.
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

ARG REX_VERSION

LABEL org.opencontainers.image.source="https://github.com/LukeEvansTech/containers"
LABEL org.opencontainers.image.description="Rex terminal session server with a small shell toolset"
LABEL org.opencontainers.image.licenses="Apache-2.0"

ENV LANG=C.UTF-8 \
    SHELL=/usr/bin/zsh

# apt verifies the package against this key, so a version bump needs no checksum edit.
COPY rex.asc /etc/apt/keyrings/rex.asc
COPY rex.sources /etc/apt/sources.list.d/rex.sources.disabled

# The account exists before the package installs: its postinst keeps an existing rex
# account, and Rex starts each terminal with the shell of the account it runs as.
# Debian ships an unrelated Perl package named rex; the exact version only exists in
# the Rex repository, so apt cannot pick the wrong one.
# hadolint ignore=DL3008
RUN useradd --uid 1000 --user-group --create-home --shell /usr/bin/zsh rex \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl git jq less openssh-client ripgrep vim-tiny zsh \
    && mv /etc/apt/sources.list.d/rex.sources.disabled /etc/apt/sources.list.d/rex.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends "rex=${REX_VERSION}" \
    && rm -rf /var/lib/apt/lists/* \
    && rex version

USER 1000:1000
WORKDIR /home/rex

CMD ["/usr/bin/rex", "server", "run", "--state-dir", "/home/rex/.local/state/rex", "--tailscale"]
