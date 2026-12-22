# Frozen-rebuild patch of lscr.io/linuxserver/syncthing (reinstated 2026-12-22,
# tm c38c2dc0; the earlier fork was retired 2026-12-15 in tm f8fe0d53 when
# v2.2.0-ls240 briefly scanned clean).
#
# Base: v2.2.0-ls241 (build 2026-12-19, Alpine 3.24.4), LinuxServer's newest.
# It still scans 3 HIGH fixable:
#  - busybox/busybox-binsh/ssl_client 1.37.0-r32: CVE-2026-124747 (fix r35),
#    CVE-2026-38754 (fix r33) -> `apk upgrade`.
#  - golang.org/x/net v0.62.0 compiled into /usr/bin/syncthing (CVE-2026-97044,
#    fix 0.64.0). ls241's binary is already on Go 1.27.5 (the stdlib CVEs that
#    ls240 carried are gone); v2.2.0 is still the newest syncthing release
#    (v2.2.1 is only an rc). So the build stage rebuilds the same v2.2.0 tag the
#    way LinuxServer does (CGO_ENABLED=0 `build.go -no-upgrade`, which gives the
#    same "modernc-sqlite, noupgrade" build tags) with x/net pinned to v0.64.0,
#    and copies it over /usr/bin/syncthing.
# Drop the build stage once a syncthing release ships x/net >= 0.64.0, and the
# whole fork once a plain -lsNNN tag scans clean (reconcile-scanner tracks it).
# The LinuxServer s6-overlay entrypoint/CMD are untouched.
#
# Build (arm64):
#   docker build --pull --no-cache --platform linux/arm64 \
#     -t 192.168.0.8:30500/syncthing:2.2.0-ls241-patched-YYYYMMDD trivy/patched-images/syncthing/
FROM golang:1.27-alpine AS build
RUN apk add --no-cache git \
 && git clone -q --depth 1 --branch v2.2.0 https://github.com/syncthing/syncthing /src
WORKDIR /src
ENV CGO_ENABLED=0 GOTOOLCHAIN=local BUILD_USER=root BUILD_HOST=buildkitsandbox
RUN go get golang.org/x/net@v0.64.0 && go mod tidy \
 && go run build.go -no-upgrade -version v2.2.0 build syncthing \
 && ./syncthing --version

FROM lscr.io/linuxserver/syncthing:v2.2.0-ls241
COPY --from=build /src/syncthing /usr/bin/syncthing
RUN apk --no-cache -U upgrade
