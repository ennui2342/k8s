# syntax=docker/dockerfile:1.7
# crane + busybox shell for the cve-scanner CronJob's discover-newer-tags
# initContainer (trivy/trivy.yaml, runs /scripts/discover.sh).
#
# Not a patched fork (no trivy/patched-images.yaml entry): upstream has no
# versioned shell-bearing crane image to catch up to. gcr.io/go-containerregistry/
# crane:debug is a floating tag on distroless/base-debug (Debian OS packages +
# stale-Go crane binary — 11 HIGH as of 2026-10-07), and versioned crane:vX tags
# are shell-less static images. Same model as k8s-toolbox/: rebuild + repush with
# a new date-suffixed tag when the weekly scan flags it or crane releases.
#
# Since 2026-12-10 (tm b4af242f) crane is compiled from upstream source at the
# release tag rather than copied out of gcr.io/go-containerregistry/crane:vX:
# upstream's v0.22.1 binary is built on an old Go 1.26.x and carried 4 HIGH
# stdlib CVEs (crypto/x509, crypto/tls, net/http; fixed in Go 1.26.9/1.26.10)
# with no newer crane release to move to. Same source, same flags as upstream's
# .goreleaser.yml (CGO_ENABLED=0, -trimpath, -s -w, Version ldflags), on the
# current golang:1.26-alpine, so each rebuild picks up the newest Go 1.26.x.
# To move crane itself, bump CRANE_VERSION + CRANE_COMMIT together.
#
# Since 2026-12-15 (tm 220f040d) the build also bumps library deps that carry
# a fixed CVE but that v0.22.1's go.mod pins older (no newer crane release):
# klauspost/compress -> v1.20.5 (CVE-2026-116591, zstd DoS, fixed in 1.20.2).
# Drop a bump once a crane release's own go.mod is at or past it.
#
# Build/push (tag: <crane version>-YYYYMMDD, arm64 nodes):
#   docker buildx build --platform linux/arm64 --pull --load \
#     -t 192.168.0.8:30500/crane:0.22.1-20261215 trivy/crane/
#   docker push 192.168.0.8:30500/crane:0.22.1-20261215
#
# discover.sh needs only crane plus busybox sh/grep -E/sed -E/awk/sort/cut.
FROM golang:1.26-alpine AS build
ARG CRANE_VERSION=v0.22.1
ARG CRANE_COMMIT=8a72a424fdecb4caa14f2d525e5d2503331442b5
ARG COMPRESS_VERSION=v1.20.5
ADD https://github.com/google/go-containerregistry.git#${CRANE_COMMIT} /src
WORKDIR /src
RUN go get github.com/klauspost/compress@${COMPRESS_VERSION} && go mod tidy \
 && rm -rf vendor
RUN CGO_ENABLED=0 go build -o /crane -trimpath \
      -ldflags="-s -w \
        -X github.com/google/go-containerregistry/cmd/crane/cmd.Version=${CRANE_VERSION} \
        -X github.com/google/go-containerregistry/pkg/v1/remote/transport.Version=${CRANE_VERSION}" \
      ./cmd/crane

FROM busybox:1.38.0-musl
COPY --from=build /crane /usr/local/bin/crane
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
LABEL org.opencontainers.image.source=https://github.com/google/go-containerregistry \
      org.opencontainers.image.revision=8a72a424fdecb4caa14f2d525e5d2503331442b5 \
      org.opencontainers.image.licenses=Apache-2.0
USER 65532
ENTRYPOINT ["/usr/local/bin/crane"]
