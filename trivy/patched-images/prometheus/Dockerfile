# Forked 2026-12-28 (cve-scanner tm fba319be).
# quay.io/prometheus/prometheus:v3.17.0-distroless (the newest release, and
# what kube-prometheus-stack 96.9.6 ships) has its prometheus and promtool
# binaries built on Go 1.27.4 with golang.org/x/net v0.63.0, flagged HIGH
# (CVE-2026-97044/97048/97049/97050/97053; stdlib fix 1.27.5, x/net fix
# 0.64.0). The OS layer (distroless debian 13) scans clean.
# Recipe: rebuild the same v3.17.0 tag with upstream's promu settings
# (CGO_ENABLED=0, tags netgo + builtinassets, prometheus/common version stamps
# for 3.17.0 at revision 09044a3c) on stock Go >= 1.27.5 with x/net pinned to
# v0.64.0, and copy both binaries over the ones in the upstream image
# (entrypoint, uid 65532 and port 9090 unchanged). The web UI is embedded in the
# binary and isn't in git, so it comes prebuilt from the release's own web-ui
# tarball (checksum from the release's sha256sums.txt), compressed and embedded
# by upstream's scripts/compress_assets.sh, not from a Node build.
# Drop this fork once a prometheus release ships Go >= 1.27.5 / x/net >= 0.64.0.
# Build for the cluster's arch (all nodes arm64):
#   docker build --platform linux/arm64 -t 192.168.0.8:30500/prometheus:v3.17.0-distroless-patched-20261228 trivy/patched-images/prometheus/
FROM golang:1.27-alpine AS build
RUN apk add --no-cache bash coreutils findutils git gzip \
 && git clone -q --depth 1 --branch v3.17.0 https://github.com/prometheus/prometheus /src
WORKDIR /src
RUN wget -q -O /tmp/ui.tar.gz https://github.com/prometheus/prometheus/releases/download/v3.17.0/prometheus-web-ui-3.17.0.tar.gz \
 && echo "7ccce00ce1179e1b9efb28c82b63b6bed11b6503be9a371cb364f6be9cb84d01  /tmp/ui.tar.gz" | sha256sum -c - \
 && tar xzf /tmp/ui.tar.gz -C web/ui \
 && scripts/compress_assets.sh
ENV CGO_ENABLED=0 GOTOOLCHAIN=local
RUN go get golang.org/x/net@v0.64.0 && git diff --stat -- go.mod && git diff -U0 -- go.mod \
 && go build -trimpath -tags netgo,builtinassets -ldflags "-X github.com/prometheus/common/version.Version=3.17.0 -X github.com/prometheus/common/version.Revision=09044a3c117f4690a75518ae0ef591a9c7181939 -X github.com/prometheus/common/version.Branch=HEAD" -o /out/ ./cmd/prometheus ./cmd/promtool

FROM quay.io/prometheus/prometheus:v3.17.0-distroless
COPY --from=build /out/prometheus /out/promtool /bin/
