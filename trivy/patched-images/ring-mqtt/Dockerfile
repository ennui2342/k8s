# ring-mqtt fork: upstream tsightler/ring-mqtt pinned to a real release (was the
# floating :latest until 2026-12-02, tm 6892ffca), plus:
#   1. an Alpine package upgrade for OS CVEs upstream hasn't picked up (5.9.3 was
#      published 2026-03-09 on Alpine 3.23 and not rebuilt since);
#   2. (since 2026-12-07, tm 014ebd53) the app's own node_modules refreshed within
#      package.json's semver ranges (`npm update`, so no dependency moves a major),
#      then devDependencies (eslint & co., unused at runtime) pruned. Package.json
#      is untouched, so the app is still ring-mqtt 5.9.3;
#   3. (since 2026-12-14, tm a76e760c) the last tar 7.x copies removed, since the
#      fix is tar 8 and nothing at runtime uses tar:
#      - /app/ring-mqtt/node_modules/tar is only required by ffmpeg-for-homebridge's
#        install.js (the npm install hook that downloads the ffmpeg binary, already
#        done at build); its index.js just exports the binary's path;
#      - the npm CLI (and npx) removed outright. ring-mqtt never runs npm: the s6 run
#        script only prints `npm -v`, and scripts/update2branch.sh (npm install) runs
#        only with BRANCH=latest|dev, which this deployment never sets. A stub keeps
#        the banner line working. (Until 2026-12-14 npm was upgraded to npm 11
#        instead, but npm 11 bundles tar 7 and npm 12 needs node >= 22.22.2.)
# Upstream's Config.User is empty (root); the container runs as root under s6,
# so no USER needs restoring after the upgrade.
# Build (arm64, the nodes are Pi 4s):
#   docker build --pull --no-cache --platform linux/arm64 -t 192.168.0.8:30500/ring-mqtt:5.9.3-patched-YYYYMMDD trivy/patched-images/ring-mqtt/
FROM tsightler/ring-mqtt:5.9.3
USER root
RUN apk update && apk upgrade --no-cache
RUN cd /app/ring-mqtt \
 && npm update \
 && npm prune --omit=dev \
 && rm -rf node_modules/tar \
 && rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx \
 && printf '#!/bin/sh\necho "not installed (removed in the k8s fork, unused at runtime)"\n' > /usr/local/bin/npm \
 && chmod 755 /usr/local/bin/npm \
 && rm -rf /root/.npm /tmp/*
