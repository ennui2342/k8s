# Frozen-rebuild patch of docker.io/kiwigrid/k8s-sidecar.
#
# Base: 2.18.0 (rebased 2026-12-21 from 2.14.3, reconcile-scanner task
# fb3f3140). Changelog 2.14.3 -> 2.18.0:
#   2.14.4/2.14.5  CI and build-dependency bumps only.
#   2.14.6         base moves to python:3.14.11 on Alpine 3.25.
#   2.14.7         upstream itself removes pip from the runtime image (the
#                  vendored msgpack/urllib3/setuptools HIGHs this fork used to
#                  strip pip for), so the pip `rm` is no longer needed here.
#   2.15.0         WATCH_SERVER_TIMEOUT / WATCH_CLIENT_TIMEOUT parsed as
#                  integers; WATCH_CLIENT_TIMEOUT is now honoured and must be
#                  > WATCH_SERVER_TIMEOUT, else raised to server + 6 with a
#                  warning (Loki's chart sets both to 60 -> client 66, a
#                  logged warning, no failure).
#   2.16.0         retry transient API errors during the initial list sync.
#   2.17.0         clearer error for a busy HEALTH_PORT; *.url downloads get
#                  their own basic-auth settings (URL_USERNAME/...), still
#                  defaulting to REQ_USERNAME/REQ_PASSWORD, so unchanged here
#                  (Grafana's sidecars use REQ_* only for the reload URL).
#   2.18.0         optional token auth for REQ_URL (unused here).
# Runtime config identical: User 65534:65534, WORKDIR /app, ENTRYPOINT
# `python -u -m sidecar`.
#
# Upstream 2.18.0 scans (trivy, --ignore-unfixed CRITICAL,HIGH, arm64)
# 0 CRITICAL + 4 HIGH, all Alpine 3.25 OS packages: busybox/busybox-binsh/
# ssl_client 1.38.0-r9 (CVE-2026-124747, fix -r12) and sqlite-libs 3.54.1-r0
# (CVE-2026-119586, fix -r1). `apk upgrade` clears them.
#
# The python:*-alpine base pins `libcrypto3=<ver>` and `libssl3=<ver>` in
# /etc/apk/world, so a plain `apk upgrade` silently leaves OpenSSL behind
# (2.14.3-patched-20261214 kept 3.5.9-r0: CVE-2026-107494/124709, tm
# f42a5bf3). The `apk add --upgrade` of the bare names replaces those pins.
#
# History: forked 2026-09-18 on 2.11.2 for 6 HIGH util-linux (libuuid)
# CVEs; rebased onto 2.13.3 (2026-10-09), 2.14.1 (2026-10-13, pip stripped),
# 2.14.3 (2026-11-11), 2.18.0 (2026-12-21).
#
# Base image runs as uid 65534:65534 (nobody, non-root): apk requires root,
# so switch back afterward to preserve the original runtime UID.
FROM docker.io/kiwigrid/k8s-sidecar:2.18.0
USER root
RUN apk update && apk upgrade --no-cache \
 && apk add --no-cache --upgrade libcrypto3 libssl3
USER 65534:65534
