# Built 2026-12-11 (tm fdda857f), upgrading telegraf 1.40.3 -> 1.40.4.
# Plain telegraf:1.40.4 (Docker Hub, index digest sha256:ed12bf60...,
# rebuilt 2026-11-26) already ships golang.org/x/net v0.63.0, clearing
# CVE-2026-78661 (fix 0.62.0) that 1.40.3 carried, but its Debian 12.15
# (bookworm) layer is still behind bookworm-security: trivy
# (--ignore-unfixed, HIGH+CRITICAL, linux/arm64) finds 5 HIGH fixable OS CVEs:
#   CVE-2025-6020    libpam*            1.5.2-6+deb12u2 -> deb12u3
#   CVE-2026-124851  libzstd1           1.5.4+dfsg2-5   -> +deb12u1
#   CVE-2026-85091   zlib1g             1:1.2.13.dfsg-1 -> +deb12u1
#   CVE-2026-53613   util-linux family  2.38.1-5+deb12u3 -> deb12u4
#   CVE-2026-136270  libc6/libc-bin     2.36-9+deb12u14 -> deb12u15
# Same-base apt upgrade, telegraf binary unchanged (1.40.4). Revert to plain
# telegraf:1.40.x once an upstream rebuild scans clean of OS CVEs.
FROM telegraf:1.40.4
RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*
