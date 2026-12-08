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
FROM tailscale/tailscale:v1.106.4
USER root
RUN apk update && apk upgrade --no-cache
