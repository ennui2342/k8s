# Forked 2026-12-22 (cve-scanner tm 91b50a09).
# quay.io/prometheus/node-exporter:v1.13.1-distroless (the newest release, and
# still what kube-prometheus-stack 96.9.1 ships) has its node_exporter binary
# built on Go 1.27.4 with golang.org/x/net below 0.64.0, flagged HIGH
# (CVE-2026-97044/97047/97048/97049/97050/97053; stdlib fix 1.27.5, x/net fix
# 0.64.0). The OS layer (distroless debian 13) scans clean.
# Recipe: rebuild the same v1.13.1 tag with upstream's promu flags
# (CGO_ENABLED=0, static, prometheus/common version stamps for 1.13.1 at
# revision 0192dd89) on stock Go >= 1.27.5 with x/net pinned to v0.64.0, and
# copy it over /bin/node_exporter in the upstream image (entrypoint, uid 65532
# and port 9100 unchanged).
# Drop this fork once a node-exporter release ships Go >= 1.27.5 / x/net >= 0.64.0.
# Build for the cluster's arch (all nodes arm64):
#   docker build --platform linux/arm64 -t 192.168.0.8:30500/node-exporter:v1.13.1-distroless-patched-20261222 trivy/patched-images/node-exporter/
FROM golang:1.27-alpine AS build
RUN apk add --no-cache git \
 && git clone -q --depth 1 --branch v1.13.1 https://github.com/prometheus/node_exporter /src
WORKDIR /src
ENV CGO_ENABLED=0 GOTOOLCHAIN=local
RUN go get golang.org/x/net@v0.64.0 && go mod tidy \
 && go build -trimpath -ldflags "-X github.com/prometheus/common/version.Version=1.13.1 -X github.com/prometheus/common/version.Revision=0192dd896337e6eeb5935024cd5d8aec431caf3a -X github.com/prometheus/common/version.Branch=HEAD -extldflags '-static'" -o /node_exporter .

FROM quay.io/prometheus/node-exporter:v1.13.1-distroless
COPY --from=build /node_exporter /bin/node_exporter
