# syntax=docker/dockerfile:1.7
# Rebuilt from source 2026-12-06 (tm 05dee637): upstream monstrenyatko/mdns-repeater:latest is
# stuck on Alpine 3.15.0, which is EOL (trivy EOSL), and an apk upgrade can't get past an EOL
# release's last packages. Upstream (github.com/monstrenyatko/docker-mdns-repeater) has had no
# commit since 20cad86 (2020-12-23) and its image no push since 2023-07-01, so there is no newer
# upstream base to pick up. Instead, compile the *same* source upstream's image was built from
# (mdns-repeater.c at 20cad86, which is also the version string the old binary prints) on a
# supported Alpine, multi-stage. Behaviour is unchanged: same C file, same flags (-f, -b, -w).
#
# Dropped from upstream's image: its run.sh/su-exec/bash entrypoint wrapper and the
# setcap cap_net_raw on the binary. mdns/worker-daemonset.yaml overrides `command:` to run
# /bin/mdns-repeater directly as root in a privileged container, so neither was ever used here.
#
# History: 2026-06-13 (commit 7a6729e) to 2026-12-06 was `apk upgrade` on top of
# monstrenyatko/mdns-repeater:latest (Alpine 3.15 backport branch), pushed as the floating
# tag latest-patched.
#
# Build (arm64 nodes):
#   docker buildx build --platform linux/arm64 --load \
#     -t 192.168.0.8:30500/mdns-repeater:<tag> trivy/patched-images/mdns-repeater/
FROM alpine:3.25.1 AS builder
ARG MDNS_REPEATER_COMMIT=20cad86ef59647195c295ebdfb9afb18604ae19c
ADD --checksum=sha256:234083171b5dd4038743a4010baa5b3ab05d990aa3319347953ef8fc85fb44b1 \
    https://raw.githubusercontent.com/monstrenyatko/docker-mdns-repeater/${MDNS_REPEATER_COMMIT}/mdns-repeater.c \
    /src/mdns-repeater.c
RUN apk add --no-cache build-base && \
    gcc -O2 -Wall -o /bin/mdns-repeater /src/mdns-repeater.c \
      -DMDNS_REPEATER_VERSION=\"${MDNS_REPEATER_COMMIT}\"

FROM alpine:3.25.1
# iptables is for the DaemonSet's `setup` initContainer, which runs this same image
# (2026-12-22, tm c048f4f0; it was stock alpine with a runtime `apk add iptables`).
RUN apk upgrade --no-cache && apk add --no-cache iptables
COPY --from=builder /bin/mdns-repeater /bin/mdns-repeater
LABEL org.opencontainers.image.source=https://github.com/monstrenyatko/docker-mdns-repeater \
      org.opencontainers.image.revision=20cad86ef59647195c295ebdfb9afb18604ae19c \
      org.opencontainers.image.licenses=GPL-2.0
ENTRYPOINT ["/bin/mdns-repeater"]
CMD ["-f", "eth0", "cni0"]
