# Frozen-rebuild patch of tailscale/tailscale — the proxy image the Tailscale
# Kubernetes operator injects into every ingress/egress/Connector/Funnel proxy
# StatefulSet it creates (ts-freshrss-ts-*, ts-k8s-connector-*, ts-linkding-ts-*,
# ts-opsimath-ts-*, ts-tm-ts-*, ts-wallabag-ts-*, ts-webdav-funnel-*).
# Image is overridden through the tailscale-operator Helm chart values
# `proxyConfig.image.repository` / `proxyConfig.image.tag`
# (tailscale/helmrelease.yaml), which the chart renders into the operator's
# PROXY_IMAGE env var. This is configured independently of the operator's own
# chart version pin (`tailscale/helmrelease.yaml`'s `chart.spec.version:
# "1.98.x"`, unchanged by this rebase) and independently of the sibling
# tailscale/k8s-operator fork — the operator happily injects a newer client
# than its own chart line, so there's no lockstep requirement here the way
# there is when the *chart line itself* moves.
#
# Base: v1.106.4 (rebased 2026-12-08 from the v1.104.1-patched fork,
# reconcile-scanner tm task 2fd9702b; earlier history: v1.98.9-patched ->
# v1.102.3-patched 2026-09-14 -> v1.104.1-patched 2026-10-20, tm f98dda28).
# reconcile-scanner found plain tailscale/tailscale:v1.106 improves on
# v1.104.1 (7 HIGH vs 28) but still doesn't fully resolve.
#
# Changelog v1.104.1 -> v1.106.4 reviewed (tailscale.com/changelog):
# - Client: v1.104.2/.7 Go 1.27.3/1.27.4; v1.104.4 SSH/Serve security fixes
#   (TS-2026-014..017); v1.104.5/.6 connectivity fixes; v1.106.3 ML-KEM-768
#   hybrid WireGuard handshakes between v1.106+ peers (backwards compatible),
#   `tailscale up --auth-exchange-attempts`; v1.106.4 `tailscale status` gains
#   a hybrid-pq label / Protocol value. No flags or TS_* env vars removed.
# - Container v1.106.3: exits when its device is deleted from the tailnet
#   (instead of running disconnected); /readyz stricter with
#   TS_ENABLE_HEALTH_CHECK=true; no longer exits when ip6tables is installed
#   but unusable; TS_TAILNET_TARGET_FQDN rule refresh; ACME renewal retry.
#   None needs a config change here: the operator (1.98.9) sets no
#   TS_ENABLE_HEALTH_CHECK or probes on these StatefulSets, and device
#   deletion isn't part of normal operation.
# - Operator-side v1.106.3/.4 breaking changes (per-proxy ServiceAccounts,
#   ProxyGroup recreation, kube-apiserver k8s-proxy >= 1.106.3, cross-origin
#   403s on the API server proxy) are about the operator itself and
#   ProxyGroups; this repo has no ProxyGroup/ProxyClass/PeerRelay resources
#   and the operator stays on its own 1.98.x chart line.
# `tailscale version` confirms 1.106.4 (go1.27.4) post-build;
# containerboot/tailscale/tailscaled are byte-identical in size to the
# unpatched base; image config (ENTRYPOINT none, CMD containerboot, root user)
# unchanged.
#
# Plain upstream v1.106.4 (Alpine 3.22.8; Go binaries now clean) scans 0
# CRITICAL + 7 HIGH, all OS packages (trivy 0.76.2, --ignore-unfixed, arm64):
# busybox/busybox-binsh/ssl_client 1.37.0-r20 CVE-2026-140044 (fixed r21),
# libcrypto3/libssl3 3.5.9-r0 CVE-2026-107494 (fixed 3.5.10-r0) and
# CVE-2026-124709 (fixed 3.5.9-r2). Same-base `apk upgrade` brings busybox
# 1.37.0-r21, openssl 3.5.10-r0 and zlib 1.4-r0: the patched image scans 0
# findings at any severity (OS layer and all three Go binaries).
#
# Drop this fork once a tailscale/tailscale release ships busybox >=
# 1.37.0-r21 and openssl >= 3.5.10-r0 (reconcile-scanner tracks this against
# `upstream_image` in trivy/patched-images.yaml).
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
 && go build -trimpath -tags ts_kube,ts_package_container -ldflags "$TS_LDFLAGS" -o /out/ ./cmd/containerboot ./cmd/tailscale ./cmd/tailscaled

FROM tailscale/tailscale:v1.106.4
USER root
COPY --from=build /out/containerboot /out/tailscale /out/tailscaled /usr/local/bin/
RUN apk update && apk upgrade --no-cache
