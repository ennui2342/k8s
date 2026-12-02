# Rebased 2026-12-02 (task 4a9e8613) onto nginx:1.31.10-trixie (from 1.31.3-trixie).
# The weekly scan found the August 1.31.3 fork had drifted to 4 CRITICAL + 51 HIGH
# fixable Debian 13.6 OS-package CVEs (apt, util-linux, curl, gzip, brotli, ...).
# 1.31.10 (2026-11-23) also carries 16 nginx security fixes since 1.31.3 (1.31.6/7/9/10,
# incl. alias/try_files buffer overflows that matter for the allsky sidecar config).
# Changelog behaviour changes checked against allsky/configmap.yaml and
# website/configmap.yaml (plain HTTP :80, proxy_pass/fastcgi_pass, no HTTP/2/3, SSL,
# working_directory or grpc): none apply.
# The upstream tag was last rebuilt 2026-11-24, before several trixie-security updates,
# so a dist-upgrade of already-installed packages still picks those up. Build with
# --no-cache --pull: a cached build silently reuses the old apt layer.
# Earlier history: forked 2026-08-14 (task bbfe45a5) on 1.31.3-trixie for libaom/libheif.
FROM nginx:1.31.10-trixie
RUN apt-get update \
    && apt-get -y --only-upgrade dist-upgrade \
    && rm -rf /var/lib/apt/lists/*
