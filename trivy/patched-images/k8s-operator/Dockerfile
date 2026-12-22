# Frozen-rebuild patch of tailscale/k8s-operator (the Tailscale Kubernetes
# operator, deployed via the tailscale-operator Helm chart — image overridden
# through HelmRelease values `operatorConfig.image`).
#
# Rebased 2026-12-09 from v1.98.9 onto v1.106.4 together with the chart move
# 1.98.x -> 1.106.x (tm 180e73d8): a v1.106 operator Fatals without the
# peerrelays.tailscale.com CRD, which only the 1.106 chart installs, so the
# operator image and the chart line must move together. Changelog 1.98 ->
# 1.106 reviewed against our usage (ingresses, one Funnel, one Connector, no
# ProxyGroups, API-server proxy off): only change that bites is per-proxy
# ServiceAccounts (1.106.3), a one-off restart of every ts-* proxy.
#
# Plain v1.106.4 (Alpine 3.22.8) still carries 7 fixable HIGH in busybox
# 1.37.0-r20 and openssl 3.5.9-r0; the apk upgrade takes busybox to r21 and
# openssl to 3.5.10-r0, same as the proxy fork (trivy/patched-images/tailscale).
#
# Build (arm64):
#   docker build --pull --no-cache --platform linux/arm64 \
#     -t 192.168.0.8:30500/k8s-operator:v1.106.4-patched trivy/patched-images/k8s-operator/
# Go rebuild (2026-12-21, tm be8145d1): every Tailscale binary in the
# v1.106.4 image (and in v1.106.6, the newest release on 2026-12-21) is built
# on Go 1.27.4 with golang.org/x/net v0.62.0, which trivy flags HIGH
# (CVE-2026-97044/97048/97049/97050/97053, stdlib fix 1.27.5, x/net fix
# 0.64.0). Same source commit as the upstream image (e0edbdac, `tailscale
# version` "1.106.4-1-te0edbdac6"), upstream's own ldflags and gotags from
# build_docker.sh, on stock Go >= 1.27.5 with x/net pinned to v0.64.0. Stock
# Go rather than Tailscale's toolchain fork, so tailscaleGoGitHash is empty;
# Tailscale supports stock Go builds. The v1.106.4 tag is fetched and
# go.mod/go.sum are assume-unchanged so Go's VCS stamp matches upstream's
# (module v1.106.5-0.20261204045104-e0edbdac684d, vcs.modified=false): a
# v0.0.0 pseudo-version makes trivy flag CVE-2022-41924 on tailscale.com,
# and a dirty tree shows as "-dirty" in `tailscale version`. Drop this stage once an upstream
# release is built on Go >= 1.27.5 with x/net >= 0.64.0.
FROM golang:1.27-alpine AS build
ARG TS_COMMIT=e0edbdac684db5bf476e8a6021d3bc8b17737a93
ARG TS_LDFLAGS="-X tailscale.com/version.longStamp=1.106.4-1-te0edbdac6 -X tailscale.com/version.shortStamp=1.106.4 -X tailscale.com/version.gitCommitStamp=e0edbdac684db5bf476e8a6021d3bc8b17737a93"
RUN apk add --no-cache git \
 && git init -q /src && cd /src \
 && git remote add origin https://github.com/tailscale/tailscale \
 && git fetch -q --depth 2 origin "$TS_COMMIT" \
 && git fetch -q --depth 1 origin tag v1.106.4 \
 && git checkout -q "$TS_COMMIT"
WORKDIR /src
ENV CGO_ENABLED=0 GOTOOLCHAIN=local
RUN go get golang.org/x/net@v0.64.0 && go mod tidy \
 && git update-index --assume-unchanged go.mod go.sum \
 && go build -trimpath -tags ts_kube,ts_package_container -ldflags "$TS_LDFLAGS" -o /out/ ./cmd/k8s-operator

FROM tailscale/k8s-operator:v1.106.4
USER root
COPY --from=build /out/k8s-operator /usr/local/bin/operator
RUN apk update && apk upgrade --no-cache
