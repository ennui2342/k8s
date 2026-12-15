# Forked 2026-12-15 (cve-scanner tm 3f2baf39). Upstream nipar44/predbat_addon:v9.10.6
# (Ubuntu 26.04.1) ships libc-bin/libc6 2.43-2ubuntu2.7: CVE-2026-136270 (HIGH, glibc
# AT_SECURE OUTPUT_CHARSET privilege escalation), fixed in 2.43-2ubuntu2.8. v9.10.8, the newest
# v9 tag, ships the same 2.7; v10.x is a major (Dependabot PR waits for a human). Recipe: a plain
# Ubuntu security upgrade of already-installed packages, nothing else changed (same tini
# entrypoint, root user, /addon tree).
# Rebuild: docker build --pull --no-cache --platform linux/arm64 \
#   -t 192.168.0.8:30500/predbat_addon:v9.10.6-patched-$(date +%Y%m%d) . && docker push <that tag>
# Revert to plain nipar44/predbat_addon once a release ships libc6 >= 2.43-2ubuntu2.8
# (reconcile-scanner watches upstream_image); Dependabot owns the line again after that.
FROM nipar44/predbat_addon:v9.10.6
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y --only-upgrade dist-upgrade \
    && rm -rf /var/lib/apt/lists/*
