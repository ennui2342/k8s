# Patch built 2026-10-21 (task 0d0e631c-eb7f-4a92-b009-33d1f988570b).
# aquasec/trivy:0.75.0 (Alpine 3.24.2) was flagged HIGH for libexpat 2.8.5-r0
# CVE-2026-77214, plus 4 fixable HIGH in the trivy Go binary itself. Upstream
# 0.76.0 fixed the Go-binary findings but kept the same Alpine base, so this
# frozen-rebuild bases on the upstream tag and upgrades the Alpine package layer.
# The trivy binary (/usr/local/bin/trivy) is untouched.
# Rebased 2026-10-29 (task e5bee7bc) onto 0.76.1 (brotli-libs/libcurl findings).
# Rebased 2026-11-12 (task 0f419765) onto 0.76.2 (git 2.54.1-r0 etc.).
# Rebased 2026-12-09 (task 87669f56, reconcile-scanner) onto 0.77.0. Plain
# 0.77.0 (Alpine 3.24.3 packages) already ships the git/zlib fixes; it scans
# 0 CRITICAL + 2 HIGH: libcrypto3/libssl3 3.5.9-r2 (CVE-2026-107494, fixed
# 3.5.10-r0). apk upgrade -> libcrypto3/libssl3 3.5.10-r0, nothing else.
# Result: 0 CRITICAL + 0 HIGH (--ignore-unfixed).
# Build for the cluster's arch (all nodes arm64):
#   docker build --platform linux/arm64 -t 192.168.0.8:30500/trivy:0.77.0-patched-20261209 trivy/patched-images/trivy/
FROM aquasec/trivy:0.77.0
RUN apk upgrade --no-cache
