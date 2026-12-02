# ring-mqtt fork: upstream tsightler/ring-mqtt pinned to a real release (was the
# floating :latest until 2026-12-02, tm 6892ffca), plus an Alpine package upgrade
# for OS CVEs upstream hasn't picked up (5.9.3 was published 2026-03-09 on
# Alpine 3.23 and not rebuilt since).
# Upstream's Config.User is empty (root); the container runs as root under s6,
# so no USER needs restoring after the upgrade.
# Build (arm64, the nodes are Pi 4s):
#   docker build --pull --platform linux/arm64 -t 192.168.0.8:30500/ring-mqtt:5.9.3-patched-YYYYMMDD trivy/patched-images/ring-mqtt/
FROM tsightler/ring-mqtt:5.9.3
USER root
RUN apk update && apk upgrade --no-cache
