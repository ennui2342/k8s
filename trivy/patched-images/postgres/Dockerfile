# syntax=docker/dockerfile:1.7
# --- gosu, rebuilt on current Go (tm a8935961) ---
# Upstream's /usr/local/bin/gosu is tianon's gosu 1.20 release binary, built with go1.24.6:
# 1 CRITICAL + 25 HIGH Go stdlib/x CVEs, and 1.20 is gosu's newest release, so no upstream
# tag clears them. This compiles the same gosu 1.20 source with gosu's own release flags
# (static, CGO off; see gosu's Dockerfile) on the floating golang:1.26 image (the weekly
# refresh picks up each Go patch release) and bumps golang.org/x/sys, its one x/ dep.
# The same stage is in trivy/patched-images/{postgres,mariadb}/Dockerfile: keep them identical.
FROM --platform=$BUILDPLATFORM golang:1.26-trixie AS gosu
ARG TARGETOS TARGETARCH
ADD https://github.com/tianon/gosu.git#1.20 /gosu
WORKDIR /gosu
RUN go get golang.org/x/sys@latest && go mod tidy \
    && CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH \
       go build -v -trimpath -ldflags '-d -w' -o /usr/local/bin/gosu . \
    && cat go.mod && go version -m /usr/local/bin/gosu

# Rebuilt 2026-12-08 (tm 1df0b55a), same recipe and base: picks up openssl
# 3.5.10-1~deb13u1 from trixie-security (CVE-2026-107494, CVE-2026-124709).
# Debian layer 0 CRITICAL / 0 HIGH again; gosu residual tracked in tm a8935961.
#
# Rebased 2026-12-02 onto postgres:18.7-trixie (tm 0566980a). The 18.6 fork
# had drifted to 4 CRITICAL + 55 HIGH fixable Debian 13.6 CVEs; plain
# 18.7-trixie (Debian 13.8) still ships zstd/libzstd1 1.5.7+dfsg-1 (2 HIGH,
# CVE-2026-124851, fixed in trixie-security), so the apt upgrade below is still
# needed. After it the Debian layer scans 0 CRITICAL / 0 HIGH. 18.6 -> 18.7
# release notes reviewed: no dump/restore; see trivy/patched-images.yaml.
#
# --- history ---
# Rebased 2026-08-19 onto upstream postgres:18.6-trixie (was postgres:18, which
# had resolved to Docker Hub's 18.4-1.pgdg13+1 build as last pulled) — tm task
# b54084fa. Resolves 1 HIGH fixable CVE:
#   CVE-2026-53615 (libblkid, Integer Overflow or Wraparound in
#   libblkid/src/partitions/dos.c) — libblkid1/util-linux/mount/login
#   2.41-5 -> 2.41.5-0+deb13u1 (Debian 13.6 trixie-security).
#
# postgres:18.6-trixie (the newest tag on the 18.x line, Docker Hub rebuilt
# 2026-08-15) already includes the Debian 13.6 trixie-security apt source in
# its sources.list, but the layer itself was baked before the util-linux
# security update was published there — confirmed live via `apt-cache policy
# libblkid1` inside the image: Candidate 2.41.5-0+deb13u1 was already
# resolvable from trixie-security, just not yet installed. A same-base apt
# upgrade closes the gap without waiting on Docker Hub to rebuild the tag
# again (verified live: libblkid1 2.41-5 -> 2.41.5-0+deb13u1 after apt-get
# upgrade).
#
# Postgres 18.4 -> 18.6 (18.5 was never released — pulled pre-ship due to a
# regression) reviewed via the official release notes
# (https://www.postgresql.org/docs/18/release-18-6.html): none of its listed
# manual-action items apply to this deployment —
#   - output_plugin_libraries whitelist (CVE-2026-6471): no logical
#     replication slots or custom output plugins in use (pg_replication_slots
#     is empty)
#   - pgp_sym_decrypt cipher rejection (CVE-2026-14663): pgcrypto extension
#     isn't installed (only plpgsql, confirmed via pg_extension)
#   - GIN index reltuples corruption / btree_gist / ltree reindex notes:
#     no GIN indexes and neither extension is installed
#   - COPY-without-terminator syntax change only affects test scripts that
#     intentionally exercise failing COPY ... FROM STDIN commands, not
#     runtime app behavior
# Pure OS-package patch-level bump plus a postgres bugfix/security point
# release, no config or schema changes needed; dump/restore not required for
# an 18.x-line upgrade.
FROM postgres:18.7-trixie
RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*
COPY --from=gosu /usr/local/bin/gosu /usr/local/bin/gosu
RUN gosu --version && gosu nobody true
