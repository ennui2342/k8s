# dnsmasq for lan-dns/ (lan.ecafe.org names now, the LAN's DHCP server after the cutover; see
# RUNBOOK "LAN names and DHCP"). Our own image, built the same way as k8s-toolbox/: there is no
# maintained upstream dnsmasq image, and CLAUDE.md rules out `apk add` at container start.
# Any 127.0.0.1:30500 image gets the weekly cve-scanner own-scan, so a flagged CVE files a task
# like any other image; rebuild with a new tag to pick up Alpine fixes.
#
# Tag: <dnsmasq version>-<YYYYMMDD>, the k8s-toolbox pattern.
# Build (arm64 nodes; --pull --no-cache so the apk upgrade layer is never a stale cache hit):
#   docker buildx build --pull --no-cache --platform linux/arm64 \
#     -t 192.168.0.8:30500/dnsmasq:<tag> --push lan-dns/image/
FROM alpine:3.25.0
RUN apk upgrade --no-cache && apk add --no-cache dnsmasq && \
    mkdir -p /var/lib/dnsmasq && chown dnsmasq:dnsmasq /var/lib/dnsmasq
# -k: stay in the foreground (container PID 1). Config comes from the mounted /etc/dnsmasq.d.
ENTRYPOINT ["/usr/sbin/dnsmasq", "-k", "--conf-file=/dev/null", "--conf-dir=/etc/dnsmasq.d,*.conf"]
