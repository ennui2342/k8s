# Frozen-rebuild patch of ghcr.io/fluxcd/kustomize-controller.
#
# Rebased 2026-12-10 (tm ba0662a5, cve-scanner) onto v1.10.3. Plain v1.10.3
# (released 2026-12-10, Alpine 3.24.4) still scans 4 HIGH: busybox/ssl_client
# 1.37.0-r31 (CVE-2026-140044, fix r32), libcrypto3/libssl3 3.5.9-r0
# (CVE-2026-107494 fix 3.5.10-r0, CVE-2026-124709 fix 3.5.9-r2) and, in the Go
# binary, golang.org/x/net v0.61.0 (CVE-2026-78661, fix 0.62.0).
#
# Recipe:
#   1. build stage: the exact v1.10.3 source, upstream's own build command
#      (CGO_ENABLED=0, -trimpath -a), with ONE dependency change:
#      golang.org/x/net v0.61.0 -> v0.62.0 (the fix version; pinned, not
#      @latest, because this fork is auto_refresh: false and rebuilt by hand).
#      Nothing else in go.mod is touched beyond what `go mod tidy` requires.
#   2. runtime: the upstream v1.10.3 image itself (same tini/git/openssh/gnupg
#      layer, USER 65534, ENTRYPOINT), `apk upgrade`d, with the rebuilt binary
#      copied over /usr/local/bin/kustomize-controller.
#
# Rebuilt 2026-12-22 (tm 7393d891, cve-scanner): x/net pin moved to v0.64.0
# (CVE-2026-97044/97047, fix 0.64.0) on Go 1.27.5 (GOTOOLCHAIN=local, so the
# golang:1.27-alpine toolchain is used, not a go.mod toolchain download), and
# the fresh apk upgrade picks up busybox r35 + sqlite-libs 3.54.1-r1.
#
# History: 2026-11-24 rebase onto v1.10.2 (tm 45894c5c), apk-upgrade only;
# forked 2026-11-13 on v1.10.1 (tm 651d6773). Earlier lineage (v1.9.4 ->
# v1.10.0-patched, dropped 2026-11-03 in 2907eab) - see git history.
ARG SRC_REF=v1.10.3

FROM --platform=$BUILDPLATFORM docker.io/library/golang:1.27-alpine AS build
ARG SRC_REF
ARG TARGETOS
ARG TARGETARCH
RUN apk add --no-cache git
RUN git clone --depth 1 --branch ${SRC_REF} \
      https://github.com/fluxcd/kustomize-controller.git /workspace
WORKDIR /workspace
ENV GOTOOLCHAIN=local
RUN go get golang.org/x/net@v0.64.0 && go mod tidy
RUN CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} \
      go build -trimpath -a -o /out/kustomize-controller main.go

FROM ghcr.io/fluxcd/kustomize-controller:${SRC_REF}
USER root
RUN apk update && apk upgrade --no-cache
COPY --from=build /out/kustomize-controller /usr/local/bin/kustomize-controller
USER 65534:65534
