# Forked 2026-12-15 (cve-scanner tm ebfcd644). eclipse-mosquitto:2.1.2-alpine (Alpine 3.23.8)
# scans 0 CRITICAL + 7 HIGH (3 unique), all OS packages with fixes already in the Alpine 3.23
# repos: busybox/busybox-binsh/ssl_client 1.37.0-r30 CVE-2026-140044 (fixed r31),
# libcrypto3/libssl3 3.5.9-r0 CVE-2026-107494 + CVE-2026-124709 (fixed 3.5.10-r0).
# The newest upstream tag, 2.1.4-alpine (Alpine 3.24.4), is no better: same busybox/openssl
# CVEs plus 3 sqlite-libs HIGHs, so there is no upstream tag to move to yet.
# Recipe: same-base apk upgrade only; mosquitto binary, entrypoint and config untouched.
# Revert to plain eclipse-mosquitto once an upstream tag ships busybox >= 1.37.0-r31 and
# openssl >= 3.5.10-r0 (reconcile-scanner watches `upstream_image` in patched-images.yaml).
# Rebuild: docker build --pull --no-cache --platform linux/arm64 \
#   -t 192.168.0.8:30500/mosquitto:2.1.2-patched-$(date +%Y%m%d) . && docker push <that tag>
# History: a 2026-05-20 fork of the same tag (gnutls CVEs, ghcr.io/ennui2342/eclipse-mosquitto:
# 2.1.2-patched, per-node import) was reverted to upstream in commit ed835f3.
FROM eclipse-mosquitto:2.1.2-alpine
RUN apk upgrade --no-cache
