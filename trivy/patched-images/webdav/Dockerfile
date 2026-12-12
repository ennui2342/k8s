# syntax=docker/dockerfile:1.7
# Frozen-rebuild of ghcr.io/hacdias/webdav:v6.0.0 (tm f7f96d25, 2026-12-12; the v5.18.1 rebuild
# before it was tm ff56acce).
#
# Every published upstream tag (v5.x and v6.0.0) ships a binary built with Go 1.26.4:
# upstream's Dockerfile builds on `golang:1.26-alpine3.22`, a variant the Docker official
# golang image no longer updates, so it is stuck on 1.26.4 and carries 13 HIGH stdlib CVEs
# (fixed in 1.26.6..1.26.10) that no upstream tag resolves. This compiles the *same* source as
# upstream's v6.0.0 (commit 5d3fccf) with upstream's own flags into the same busybox:1.38-musl
# runtime stage, user, WORKDIR and CMD, only on the current `golang:1.26-alpine`.
#
# The floating `golang:1.26-alpine` / `busybox:1.38-musl` bases are deliberate: the weekly
# refresh (refresh.py, --pull --no-cache) then picks up each new Go 1.26.x patch release.
#
# v6 runs as 1000:1000 with WORKDIR /data; webdav/deployment.yaml chowns the NFS data to
# 1000:1000 in an initContainer and passes `-c /config.yml`.
#
# Build (arm64 nodes):
#   docker buildx build --platform linux/arm64 --load \
#     -t 192.168.0.8:30500/webdav:<tag> trivy/patched-images/webdav/
FROM golang:1.26-alpine AS build
ARG WEBDAV_VERSION=v6.0.0
ARG WEBDAV_COMMIT=5d3fccf696b2c0307822c951ad22525e4deb4b73
ADD https://github.com/hacdias/webdav.git#${WEBDAV_COMMIT} /webdav
WORKDIR /webdav
RUN go mod download && \
    go build -o main -trimpath \
      -ldflags="-s -w -X 'github.com/hacdias/webdav/v6/cmd.version=${WEBDAV_VERSION}' -X 'github.com/hacdias/webdav/v6/internal/lib.DefaultAddress=0.0.0.0'" .

FROM busybox:1.38-musl
COPY --from=build /webdav/main /bin/webdav
# Owned by the user, so a new named volume is writable (as upstream).
RUN mkdir /data && chown 1000:1000 /data
LABEL org.opencontainers.image.source=https://github.com/hacdias/webdav \
      org.opencontainers.image.revision=5d3fccf696b2c0307822c951ad22525e4deb4b73 \
      org.opencontainers.image.licenses=MIT
USER 1000:1000
WORKDIR /data
EXPOSE 6065
HEALTHCHECK CMD [ "wget", "-q", "--spider", "http://127.0.0.1:6065/__webdav__/health" ]
ENTRYPOINT [ "webdav" ]
CMD [ "-c", "/etc/webdav/config.yml" ]
