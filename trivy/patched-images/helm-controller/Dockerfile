# Frozen-rebuild patch of ghcr.io/fluxcd/helm-controller.
#
# Forked 2026-12-10 (tm d7f1289e, cve-scanner) at v1.7.3. The deployed v1.7.1
# had 4 HIGH; v1.7.3 (released 2026-12-10) ships golang.org/x/net v0.62.0, which
# clears the Go-binary one (CVE-2026-78661), but its Alpine 3.24.4 base still
# has 3 HIGH: busybox/busybox-binsh/ssl_client 1.37.0-r31 (CVE-2026-140044, fix
# r32) and libcrypto3/libssl3 3.5.9-r0 (CVE-2026-107494 fix 3.5.10-r0,
# CVE-2026-124709 fix 3.5.9-r2).
#
# Recipe: the upstream v1.7.3 image itself, `apk upgrade`d. Controller binary,
# ENTRYPOINT and USER 65534 untouched.
ARG SRC_REF=v1.7.3

FROM ghcr.io/fluxcd/helm-controller:${SRC_REF}
USER root
RUN apk update && apk upgrade --no-cache
USER 65534:65534
