# syntax=docker/dockerfile:1.7
# Frozen-rebuild of ghcr.io/hacdias/webdav:v5.18.1 (tm ff56acce, 2026-12-09).
#
# Every published upstream tag (v5.16.0, v5.18.1, even v6.0.0) ships a binary built with Go
# 1.26.4: upstream's Dockerfile builds on `golang:1.26-alpine3.22`, a variant the Docker
# official golang image no longer updates, so it is stuck on 1.26.4. That leaves 13 HIGH
# stdlib CVEs (fixed in 1.26.6..1.26.10) that no upstream tag resolves. This compiles the
# *same* source as upstream's v5.18.1 (commit 0a79307) with the same flags and the same
# busybox:1.38-musl runtime stage, only on the current `golang:1.26-alpine` (Go 1.26.12 at
# build time). Behaviour is unchanged: same code, same entrypoint, still runs as root with
# no WORKDIR (webdav/deployment.yaml passes `-c /config.yml`).
#
# The floating `golang:1.26-alpine` / `busybox:1.38-musl` bases are deliberate: the weekly
# refresh (refresh.py, --pull --no-cache) then picks up each new Go 1.26.x patch release.
#
# v5 is upstream's last release line before v6 (2026-12-09), and upstream says 5.x gets no
# more security fixes; the v6 migration is tracked separately (see trivy/patched-images.yaml).
#
# Build (arm64 nodes):
#   docker buildx build --platform linux/arm64 --load \
#     -t 192.168.0.8:30500/webdav:<tag> trivy/patched-images/webdav/
FROM golang:1.26-alpine AS build
ARG WEBDAV_VERSION=v5.18.1
ARG WEBDAV_COMMIT=0a79307416a567d9f976c3f57042e653c8f24635
ADD https://github.com/hacdias/webdav.git#${WEBDAV_COMMIT} /webdav
WORKDIR /webdav
RUN go mod download && \
    go build -o main -trimpath \
      -ldflags="-s -w -X 'github.com/hacdias/webdav/v5/cmd.version=${WEBDAV_VERSION}'" .

FROM busybox:1.38-musl
COPY --from=build /webdav/main /bin/webdav
LABEL org.opencontainers.image.source=https://github.com/hacdias/webdav \
      org.opencontainers.image.revision=0a79307416a567d9f976c3f57042e653c8f24635 \
      org.opencontainers.image.licenses=MIT
EXPOSE 6065
HEALTHCHECK CMD [ "wget", "-q", "--spider", "http://127.0.0.1:6065/__webdav__/health" ]
ENTRYPOINT [ "webdav" ]
