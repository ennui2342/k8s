# Frozen-rebuild patch of ghcr.io/fluxcd/source-controller.
#
# Forked 2026-12-11 (tm 547c11be, cve-scanner) at v1.10.3. The deployed
# v1.10.1 (Alpine 3.24.3) had 4 HIGH; v1.10.3 (released 2026-12-10) ships
# golang.org/x/net v0.62.0, which clears the Go-binary one (CVE-2026-78661),
# but its Alpine 3.24.4 base still has 3 HIGH: busybox/busybox-binsh/ssl_client
# 1.37.0-r31 (CVE-2026-140044, fix r32) and libcrypto3/libssl3 3.5.9-r0
# (CVE-2026-107494 fix 3.5.10-r0, CVE-2026-124709 fix 3.5.9-r2).
#
# Converted 2026-12-22 (tm db106c1b, cve-scanner) from apk-upgrade-only to the
# source-rebuild shape of the other Flux forks: v1.10.3's golang.org/x/net v0.62.0
# is itself flagged now (CVE-2026-97044/97047, fix 0.64.0).
#
# Recipe:
#   1. build stage: the exact v1.10.3 source (incl. the ./api submodule that
#      go.mod replaces in), upstream's own build command (CGO_ENABLED=0,
#      -trimpath -a) on Go 1.27.5 (GOTOOLCHAIN=local), with ONE dependency
#      change: golang.org/x/net v0.62.0 -> v0.64.0 (pinned, the fix version).
#      Drop the pin once a fluxcd release ships it.
#   2. runtime: the upstream v1.10.3 image itself (ca-certificates, USER 65534,
#      ENTRYPOINT), `apk upgrade`d, with the rebuilt binary copied over
#      /usr/local/bin/source-controller.
ARG SRC_REF=v1.10.3

FROM --platform=$BUILDPLATFORM docker.io/library/golang:1.27-alpine AS build
ARG SRC_REF
ARG TARGETOS
ARG TARGETARCH
RUN apk add --no-cache git
RUN git clone --depth 1 --branch ${SRC_REF} \
      https://github.com/fluxcd/source-controller.git /workspace
WORKDIR /workspace
ENV GOTOOLCHAIN=local
RUN go get golang.org/x/net@v0.64.0 && go mod tidy
RUN CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} \
      go build -trimpath -a -o /out/source-controller main.go

FROM ghcr.io/fluxcd/source-controller:${SRC_REF}
USER root
RUN apk update && apk upgrade --no-cache
COPY --from=build /out/source-controller /usr/local/bin/source-controller
USER 65534:65534
