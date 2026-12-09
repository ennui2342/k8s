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
FROM tailscale/k8s-operator:v1.106.4
USER root
RUN apk update && apk upgrade --no-cache
