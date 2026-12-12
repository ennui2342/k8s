# Rebuild of registry.k8s.io/sig-storage/nfs-subdir-external-provisioner
# from a pinned upstream master commit, onto a supported base.
#
# History: forked 2026-10-25 (tm b1f467fc) as a frozen rebuild of the v4.0.2
# tag (2021, still the newest tag ever published; its base is EOSL Debian 9
# distroless). tm 5edc3508 (2026-12-09) bumped the leaf Go modules, leaving
# 8 HIGH in k8s.io/kubernetes v1.18.0 that only a newer k8s line fixes.
#
# Since tm fc02d5c9 (2026-12-12) the source is upstream master at a pinned
# commit (SRC_COMMIT), not the v4.0.2 tag: master has dropped
# k8s.io/kubernetes entirely and is on client-go v0.35.1 +
# sig-storage-lib-external-provisioner v6.3.0, but no release has been cut
# from it. Behaviour changes v4.0.2 -> 05abcf2e that matter here (reviewed):
#   * Provision now chowns each new dir to NFS_DEFAULT_UID:GID (default 0:0)
#     and fails if chown/chmod fails. Our export has no root_squash (PV dirs
#     are 0:0 already), so this is a no-op; mode stays 0777 by default.
#   * Optional PVC annotations k8s-sigs.io/nfs-directory-{mode,uid,gid}.
#   * An empty pathPattern result no longer provisions the export root (we
#     don't use pathPattern).
#   * Delete maps the PV path by replacing NFS_PATH with /persistentvolumes
#     instead of taking the basename: identical for our flat layout;
#     archiveOnDelete handling is unchanged.
#   * Leader election: lib v6.3.0 still asks client-go for an "endpoints"
#     lock, which client-go >= 0.24 refuses (klog.Fatalf at startup). Our
#     Deployment sets ENABLE_LEADER_ELECTION=false (1 replica, Recreate), so it
#     never gets there. Do NOT turn leader election on with this build.
# Moving SRC_COMMIT is a reviewed change (re-read the cmd/ diff), not a
# routine refresh. golang.org/x/{crypto,net,text,oauth2} still float @latest so the weekly
# patched-refresh rebuild picks up their fixes.
#
# Runtime contract kept identical to upstream: single static binary at
# /nfs-subdir-external-provisioner as ENTRYPOINT, runs as root (uid 0; it
# mkdir/chmod/chowns subdirectories on the NFS export mounted at
# /persistentvolumes), no shell needed.
FROM --platform=$BUILDPLATFORM docker.io/library/golang:1.27-bookworm AS build
ARG TARGETOS
ARG TARGETARCH
ARG SRC_COMMIT=05abcf2e07f5f121e313f531c03bd5ccccbe6c9b
RUN git clone https://github.com/kubernetes-sigs/nfs-subdir-external-provisioner.git /src \
 && git -C /src checkout --detach ${SRC_COMMIT}
WORKDIR /src
# upstream's go.mod `replace`s x/crypto, x/net and yaml.v3 to stale versions,
# so a plain `go get` can't move them: drop those replaces first.
RUN go mod edit -dropreplace=golang.org/x/crypto -dropreplace=golang.org/x/net \
      -dropreplace=gopkg.in/yaml.v3 \
 && go get \
      gopkg.in/yaml.v3@v3.0.1 \
      golang.org/x/crypto@latest golang.org/x/net@latest \
      golang.org/x/text@latest golang.org/x/oauth2@latest \
 && go mod tidy
RUN CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} \
      go build -mod=mod -trimpath -ldflags '-s -w -extldflags "-static"' \
      -o /out/nfs-subdir-external-provisioner ./cmd/nfs-subdir-external-provisioner \
 && go vet -mod=mod ./cmd/...

FROM gcr.io/distroless/static-debian13:latest
LABEL maintainers="Kubernetes Authors" \
      description="NFS subdir external provisioner (upstream master 05abcf2e, client-go v0.35, rebuilt on distroless static-debian13)" \
      revision="05abcf2e07f5f121e313f531c03bd5ccccbe6c9b"
COPY --from=build /out/nfs-subdir-external-provisioner /nfs-subdir-external-provisioner
USER 0
ENTRYPOINT ["/nfs-subdir-external-provisioner"]
