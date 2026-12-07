# ring-mqtt fork: upstream tsightler/ring-mqtt pinned to a real release (was the
# floating :latest until 2026-12-02, tm 6892ffca), plus:
#   1. an Alpine package upgrade for OS CVEs upstream hasn't picked up (5.9.3 was
#      published 2026-03-09 on Alpine 3.23 and not rebuilt since);
#   2. (since 2026-12-07, tm 014ebd53) the npm CLI bundled with the node base image
#      upgraded to the newest npm 11. ring-mqtt never uses npm at runtime (the s6
#      run script only prints `npm -v`), it's just CVE surface (tar, glob, minimatch,
#      cross-spawn, sigstore, ...). npm 12 needs node >= 22.22.2; the base is 22.22.1;
#   3. (same) the app's own node_modules refreshed within package.json's semver
#      ranges (`npm update`, so no dependency moves a major), then devDependencies
#      (eslint & co., unused at runtime) pruned. Package.json is untouched, so the
#      app is still ring-mqtt 5.9.3.
# Upstream's Config.User is empty (root); the container runs as root under s6,
# so no USER needs restoring after the upgrade.
# Build (arm64, the nodes are Pi 4s):
#   docker build --pull --no-cache --platform linux/arm64 -t 192.168.0.8:30500/ring-mqtt:5.9.3-patched-YYYYMMDD trivy/patched-images/ring-mqtt/
FROM tsightler/ring-mqtt:5.9.3
USER root
RUN apk update && apk upgrade --no-cache
RUN npm install -g npm@11 \
 && cd /app/ring-mqtt \
 && npm update \
 && npm prune --omit=dev \
 && rm -rf /root/.npm /tmp/*
