# syntax=docker/dockerfile:1.7
# Frozen-rebuild of mariadb:11.8.10 (tm a8935961, 2026-12-12), for allsky-db and isfdb-db.
# Same server, same entrypoint (docker-entrypoint.sh drops root -> mysql with gosu); only
# /usr/local/bin/gosu is swapped for one built on current Go (stage below), plus a same-base
# apt upgrade like every other frozen-rebuild. Revert to plain mariadb:11.8.x once upstream
# ships a gosu built on a current Go (the reconcile scanner checks this weekly).
#
# Build (arm64 nodes):
#   docker buildx build --platform linux/arm64 --load \
#     -t 192.168.0.8:30500/mariadb:<tag> trivy/patched-images/mariadb/

# --- gosu, rebuilt on current Go (tm a8935961) ---
# Upstream's /usr/local/bin/gosu is tianon's gosu 1.20 release binary, built with go1.24.6:
# 1 CRITICAL + 25 HIGH Go stdlib/x CVEs, and 1.20 is gosu's newest release, so no upstream
# tag clears them. This compiles the same gosu 1.20 source with gosu's own release flags
# (static, CGO off; see gosu's Dockerfile) on the floating golang:1.26 image (the weekly
# refresh picks up each Go patch release) and bumps golang.org/x/sys, its one x/ dep.
# The same stage is in trivy/patched-images/{postgres,mariadb}/Dockerfile: keep them identical.
FROM --platform=$BUILDPLATFORM golang:1.26-trixie AS gosu
ARG TARGETOS TARGETARCH
ADD https://github.com/tianon/gosu.git#1.20 /gosu
WORKDIR /gosu
RUN go get golang.org/x/sys@latest && go mod tidy \
    && CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH \
       go build -v -trimpath -ldflags '-d -w' -o /usr/local/bin/gosu . \
    && cat go.mod && go version -m /usr/local/bin/gosu

FROM mariadb:11.8.10
RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*
COPY --from=gosu /usr/local/bin/gosu /usr/local/bin/gosu
RUN gosu --version && gosu nobody true
