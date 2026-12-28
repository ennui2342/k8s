# Forked 2026-12-28 (cve-scanner tm 7e765362).
# telegraf:1.41.0 (the newest release) has golang.org/x/net v0.63.0 in its
# binary, flagged HIGH (CVE-2026-97044, fixed 0.64.0). Its Debian 12.15 layer
# scanned clean, and upstream master already carries the x/net bump.
# Recipe: rebuild the same v1.41.0 tag with upstream's Makefile settings
# (CGO_ENABLED=0, -w -s, internal.Version/Commit/Branch stamps for 15a44186, all
# plugins) with x/net pinned to v0.64.0, copy it over /usr/bin/telegraf in the
# upstream image (entrypoint, user and port 8125 unchanged), and apt-get upgrade
# the OS layer so the weekly refresh keeps it current.
#
# Memory: this is a large Go build sharing the Mac's Docker VM (8 GB) with
# Frigate and others, so it runs 2 compiles at a time with a soft memory limit
# each, and raises its own oom_score_adj: if memory still runs out, the build is
# killed, not a neighbour. The cache mounts survive a failed or --no-cache build.
# Drop this fork once a telegraf release ships x/net >= 0.64.0 (1.41.1, due
# 2027-01-11 upstream).
# Build for the cluster's arch (all nodes arm64):
#   docker build --platform linux/arm64 -t 192.168.0.8:30500/telegraf:1.41.0-patched-20261228 trivy/patched-images/telegraf/
FROM golang:1.27-alpine AS build
RUN apk add --no-cache git \
 && git clone -q --depth 1 --branch v1.41.0 https://github.com/influxdata/telegraf /src
WORKDIR /src
ENV CGO_ENABLED=0 GOTOOLCHAIN=local GOFLAGS=-p=2 GOMEMLIMIT=2GiB
RUN --mount=type=cache,target=/root/.cache/go-build \
    --mount=type=cache,target=/go/pkg/mod \
    echo 1000 > /proc/self/oom_score_adj \
 && go version && go get golang.org/x/net@v0.64.0 && git diff -U0 -- go.mod \
 && go build -ldflags "-w -s -X github.com/influxdata/telegraf/internal.Commit=15a44186 -X github.com/influxdata/telegraf/internal.Branch=HEAD -X github.com/influxdata/telegraf/internal.Version=1.41.0" -o /telegraf ./cmd/telegraf

FROM telegraf:1.41.0
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*
COPY --from=build /telegraf /usr/bin/telegraf
