# Forked 2026-12-28 (cve-scanner tm ae30af94).
# quay.io/prometheus/alertmanager:v0.35.1-distroless (the newest release, and
# what kube-prometheus-stack 96.9.6 ships) has its alertmanager and amtool
# binaries built on Go 1.27.4 with golang.org/x/net v0.61.0, flagged HIGH
# (CVE-2026-78661/97044/97048/97049/97050/97053; stdlib fix 1.27.5, x/net fix
# 0.64.0). The OS layer (distroless debian 13) scans clean.
# Recipe: rebuild the same v0.35.1 tag with upstream's promu settings
# (CGO_ENABLED=0, netgo, prometheus/common version stamps for 0.35.1 at
# revision cc2a702d) on stock Go >= 1.27.5 with x/net pinned to v0.64.0, and
# copy both binaries over the ones in the upstream image (entrypoint, uid 65532
# and port 9093 unchanged). The web UI is embedded in the binary and isn't in
# git, so it comes prebuilt from the release's own web-ui tarball (checksum
# from the release's sha256sums.txt), not from a Node/Elm build.
# Drop this fork once an alertmanager release ships Go >= 1.27.5 / x/net >= 0.64.0.
# Build for the cluster's arch (all nodes arm64):
#   docker build --platform linux/arm64 -t 192.168.0.8:30500/alertmanager:v0.35.1-distroless-patched-20261228 trivy/patched-images/alertmanager/
FROM golang:1.27-alpine AS build
RUN apk add --no-cache git \
 && git clone -q --depth 1 --branch v0.35.1 https://github.com/prometheus/alertmanager /src
WORKDIR /src
RUN wget -q -O /tmp/ui.tar.gz https://github.com/prometheus/alertmanager/releases/download/v0.35.1/alertmanager-web-ui-0.35.1.tar.gz \
 && echo "c1d5fc13bcfe8acac52993ce77378f60507c04a933182feb99524f948d6b1dd4  /tmp/ui.tar.gz" | sha256sum -c - \
 && tar xzf /tmp/ui.tar.gz -C ui/app
ENV CGO_ENABLED=0 GOTOOLCHAIN=local
RUN go get golang.org/x/net@v0.64.0 && go mod tidy \
 && go build -trimpath -tags netgo -ldflags "-X github.com/prometheus/common/version.Version=0.35.1 -X github.com/prometheus/common/version.Revision=cc2a702d3833dcdb115465827b2820cdef8a0a38 -X github.com/prometheus/common/version.Branch=HEAD" -o /out/ ./cmd/alertmanager ./cmd/amtool

FROM quay.io/prometheus/alertmanager:v0.35.1-distroless
COPY --from=build /out/alertmanager /out/amtool /bin/
