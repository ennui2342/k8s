# Frozen-rebuild patch of ghcr.io/fluxcd/notification-controller.
#
# Forked 2026-12-11 (tm 88202870, cve-scanner) at v1.10.2. The deployed
# v1.10.0 (Alpine 3.24.3) had 4 HIGH; plain v1.10.2 (newest release,
# 2026-12-10, Alpine 3.24.4) still carries busybox/ssl_client 1.37.0-r31
# (CVE-2026-140044, fix r32), libcrypto3/libssl3 3.5.9-r0 (CVE-2026-107494
# fix 3.5.10-r0, CVE-2026-124709 fix 3.5.9-r2) and, in the Go binary,
# golang.org/x/net v0.61.0 (CVE-2026-78661, fix 0.62.0).
#
# Recipe (same shape as the kustomize/image-*-controller forks):
#   1. build stage: the exact v1.10.2 source (incl. the ./api submodule that
#      go.mod replaces in), upstream's own build command (CGO_ENABLED=0,
#      -trimpath -a), with ONE dependency change:
#      golang.org/x/net v0.61.0 -> v0.62.0 (pinned, the fix version).
#      2026-12-15 (tm f70154e0): also github.com/klauspost/compress -> v1.20.5
#      (CVE-2026-116591, zstd DoS, fix 1.20.2; v1.10.2's go.mod pins an older one).
#      Drop both pins once a fluxcd release ships them.
#   2. runtime: the upstream v1.10.2 image itself (ca-certificates, USER 65534,
#      ENTRYPOINT), `apk upgrade`d, with the rebuilt binary copied over
#      /usr/local/bin/notification-controller.
#
# Rebuilt 2026-12-22 (tm db106c1b, cve-scanner): x/net pin moved to v0.64.0
# (CVE-2026-97044/97047, fix 0.64.0) on Go 1.27.5 (GOTOOLCHAIN=local), plus a
# fresh apk upgrade (busybox r35). Same change as the kustomize-controller fork.
ARG SRC_REF=v1.10.2

FROM --platform=$BUILDPLATFORM docker.io/library/golang:1.27-alpine AS build
ARG SRC_REF
ARG TARGETOS
ARG TARGETARCH
RUN apk add --no-cache git
RUN git clone --depth 1 --branch ${SRC_REF} \
      https://github.com/fluxcd/notification-controller.git /workspace
WORKDIR /workspace
ENV GOTOOLCHAIN=local
RUN go get golang.org/x/net@v0.64.0 github.com/klauspost/compress@v1.20.5 && go mod tidy
RUN CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} \
      go build -trimpath -a -o /out/notification-controller main.go

FROM ghcr.io/fluxcd/notification-controller:${SRC_REF}
USER root
RUN apk update && apk upgrade --no-cache
COPY --from=build /out/notification-controller /usr/local/bin/notification-controller
USER 65534:65534
