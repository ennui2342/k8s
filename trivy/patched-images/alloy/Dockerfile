# Forked 2026-12-22 (cve-scanner tm b07ee4ab), used by monitoring/pod-logs and
# monitoring/syslog-receiver.
# grafana/alloy:v1.23.0 (the newest release) has 3 fixable HIGH: login/passwd
# CVE-2026-150246 (Ubuntu shadow, an OS package) and golang.org/x/net v0.63.0
# CVE-2026-97044/97047 in /bin/alloy (fixed 0.64.0). Its Go, 1.27.5, is current.
# Recipe: rebuild the same v1.23.0 tag the way upstream's own Dockerfile does
# (same build image, tags, `make alloy`, embedded UI) with x/net bumped to
# v0.64.0 in both Go modules (upstream main already carries that bump), copy it
# over /bin/alloy in the upstream image, and apt-get upgrade the OS layer.
# SKIP_CODE_GENERATION=1 uses the collector code committed at the tag.
#
# Memory: this is a very large Go build sharing the Mac's Docker VM (8 GB) with
# Frigate and others, so it runs 2 compiles at a time (6 ran out of memory) with
# a soft memory limit each, and raises its own oom_score_adj: if memory still
# runs out, the build is killed, not a neighbour. The cache mounts survive a
# failed or --no-cache build, so a retry resumes where it stopped.
# Drop this fork once an Alloy release ships x/net >= 0.64.0 and a clean OS layer.
# Build for the cluster's arch (all nodes arm64):
#   docker build --platform linux/arm64 -t 192.168.0.8:30500/alloy:v1.23.0-patched-20261222 trivy/patched-images/alloy/
FROM grafana/alloy-build-image:v0.1.40 AS build
RUN git clone -q --depth 1 --branch v1.23.0 https://github.com/grafana/alloy /src/alloy
WORKDIR /src/alloy
RUN cd internal/web/ui && npm ci --no-audit --no-fund && npm run build
ENV GOTOOLCHAIN=local GOFLAGS=-p=2 GOMEMLIMIT=2GiB
RUN --mount=type=cache,target=/root/.cache/go-build \
    --mount=type=cache,target=/go/pkg/mod \
    echo 1000 > /proc/self/oom_score_adj \
 && go get golang.org/x/net@v0.64.0 \
 && (cd collector && go get golang.org/x/net@v0.64.0 && go mod tidy) \
 && git diff --stat && git diff -U0 -- go.mod collector/go.mod \
 && RELEASE_BUILD=1 VERSION=v1.23.0 GO_TAGS="netgo embedalloyui promtail_journal_enabled" \
    SKIP_UI_BUILD=1 SKIP_CODE_GENERATION=1 make alloy

FROM grafana/alloy:v1.23.0
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*
COPY --from=build --chown=473:473 /src/alloy/build/alloy /bin/alloy
