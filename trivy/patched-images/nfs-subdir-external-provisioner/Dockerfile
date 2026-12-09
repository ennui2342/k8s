# Frozen-rebuild of registry.k8s.io/sig-storage/nfs-subdir-external-provisioner:v4.0.2
# onto a supported base (tm task b1f467fc).
#
# Why: upstream v4.0.2 (2021) is still the newest tag ever published to
# registry.k8s.io, and its base is gcr.io/distroless/static on Debian 9
# (stretch) — EOL, so trivy reports EOSL and no OS advisories will ever ship
# for it. No newer upstream tag exists to move to.
#
# Recipe: rebuild the exact v4.0.2 source (same commit the upstream image was
# built from — fab8b562, unchanged go.mod/go.sum/deps) with a current Go
# toolchain, statically (CGO_ENABLED=0, same as upstream's Makefile), and put
# the binary on distroless/static-debian13. No code changes. The toolchain
# (go1.14 -> current) clears the old Go stdlib CVEs baked into the upstream
# binary.
#
# Dependency bumps (tm 5edc3508, 2026-12-09): the 2020-era Go modules v4.0.2
# pins carried 37 HIGH fixable CVEs, so the build stage `go get`s fixed
# versions of the leaf libraries only, never the k8s.io/* modules (client-go/
# apimachinery 0.18 + sig-storage-lib-external-provisioner v6 stay exactly as
# upstream pinned them; bumping those is a real port, not a rebuild):
#   golang.org/x/{crypto,net,text,oauth2} @latest  (API-stable; @latest so the
#     weekly patched-refresh rebuild picks up future x/ fixes by itself)
#   github.com/gogo/protobuf v1.3.2, github.com/prometheus/client_golang
#     v1.11.1 (the CVE fix versions, same major)
#   github.com/json-iterator/go v1.1.12 + modern-go/reflect2 v1.0.2 (the pair
#     that's safe on Go >= 1.18; reflect2 1.0.1 is not)
# Residual: 8 HIGH in k8s.io/kubernetes v1.18.0 itself (kubelet/apiserver
# advisories; only a client-side util subset is linked in), not fixable
# without porting the provisioner to a current k8s/client-go line.
#
# Runtime contract kept identical to upstream: single static binary at
# /nfs-subdir-external-provisioner as ENTRYPOINT, runs as root (uid 0 — the
# upstream image's User is "0"; it mkdir/chmods subdirectories on the NFS
# export mounted at /persistentvolumes), no shell needed.
FROM --platform=$BUILDPLATFORM docker.io/library/golang:1.27-bookworm AS build
ARG TARGETOS
ARG TARGETARCH
ARG SRC_REF=v4.0.2
RUN git clone --depth 1 --branch ${SRC_REF} \
      https://github.com/kubernetes-sigs/nfs-subdir-external-provisioner.git /src
WORKDIR /src
RUN go get \
      golang.org/x/crypto@latest golang.org/x/net@latest \
      golang.org/x/text@latest golang.org/x/oauth2@latest \
      github.com/gogo/protobuf@v1.3.2 \
      github.com/prometheus/client_golang@v1.11.1 \
      github.com/json-iterator/go@v1.1.12 \
      github.com/modern-go/reflect2@v1.0.2 \
 && go mod tidy
RUN CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} \
      go build -mod=mod -trimpath -ldflags '-s -w -extldflags "-static"' \
      -o /out/nfs-subdir-external-provisioner ./cmd/nfs-subdir-external-provisioner

FROM gcr.io/distroless/static-debian13:latest
LABEL maintainers="Kubernetes Authors" \
      description="NFS subdir external provisioner (v4.0.2, leaf Go deps bumped, rebuilt on distroless static-debian13)" \
      revision="v4.0.2"
COPY --from=build /out/nfs-subdir-external-provisioner /nfs-subdir-external-provisioner
USER 0
ENTRYPOINT ["/nfs-subdir-external-provisioner"]
