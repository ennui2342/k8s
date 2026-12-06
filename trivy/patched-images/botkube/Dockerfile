# Rebased 2026-12-06 (tm 023150c4): upstream's Alpine 3.18.9 base went EOL (trivy EOSL), and
# an apk upgrade can't get past an EOL release's last packages. botkube upstream has shipped
# nothing since v1.14.0 (2024-11-13), so there is no newer upstream base to pick up. Instead,
# take the unchanged v1.14.0 botkube-agent binary (statically linked Go, no libc dependency)
# from the upstream image and rebuild upstream's own Dockerfile steps on a supported Alpine:
# git + openssh client, the botkube user/group (uid/gid 1001), the same entrypoint.
# Dropped: upstream's full openssh (server included) and its build-time ssh-keyscan into
# /root/.ssh, which the agent (running as botkube) never reads; we use no git-sourced config.
# Residual CVEs are in the botkube-agent Go binary itself (tm d902aaf8); no base change can
# touch them.
#
# History: 2026-12-02 (tm 3cf1edad) and 2026-07-25 (tm b9277318) were `apk upgrade` rebuilds
# on top of ghcr.io/kubeshop/botkube:v1.14.0 (Alpine 3.18.9).
FROM ghcr.io/kubeshop/botkube:v1.14.0 AS upstream

FROM alpine:3.25.0
RUN apk upgrade --no-cache && \
    apk add --no-cache git openssh-client ca-certificates && \
    addgroup --gid 1001 botkube && \
    adduser -S --uid 1001 --ingroup botkube botkube
COPY --from=upstream /usr/local/bin/botkube-agent /usr/local/bin/botkube-agent
LABEL org.opencontainers.image.source=git@github.com:kubeshop/botkube.git \
      org.opencontainers.image.title=Botkube \
      org.opencontainers.image.version=v1.14.0 \
      org.opencontainers.image.licenses=MIT
USER botkube
ENTRYPOINT ["/bin/sh", "-c", "/usr/local/bin/botkube-agent"]
