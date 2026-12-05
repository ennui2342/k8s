# Frozen-rebuild patch of lscr.io/linuxserver/syncthing.
#
# Base: v2.1.7-ls238 (build 2026-11-21), the newest LinuxServer build
# (Alpine 3.24.4). Rebased 2026-12-05 from v2.1.3-ls228 (Alpine 3.23.5), whose
# base carried 1 CRITICAL + 28 HIGH fixable CVEs (brotli CVE-2026-111497,
# curl 8.22/8.23 fixes, ...). ls238 already ships brotli-libs 1.2.1-r0 and
# curl/libcurl 8.23.0-r0; `apk upgrade` additionally picks up packages
# published to alpine v3.24/main since that build (openssl 3.5.10-r0,
# busybox r32, zstd-libs, shadow, apk-tools).
#
# Syncthing 2.1.3 -> 2.1.7 is bugfix-only (no config or protocol breaking
# changes). The LinuxServer s6-overlay entrypoint/CMD are untouched.
#
# Rebuild + repush with a new -lsNNN base + tag suffix whenever LinuxServer
# ships a newer build, or drop this fork entirely once a plain upstream tag
# scans clean (reconcile-scanner tracks this).
FROM lscr.io/linuxserver/syncthing:v2.1.7-ls238

RUN apk --no-cache -U upgrade
