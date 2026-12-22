# Shared minimal utility image for this repo's lightweight CronJobs (health-monitor,
# pvc-usage-monitor, nas-monitor, trivy's notify container, syncthing's conflict
# monitor, linkding's task-sync) — see CLAUDE.md's "Monitoring & Alerting" section
# for the incident that prompted this: these CronJobs each independently ran
# `apk add`/`apk update && apk upgrade` fresh on every single invocation (no
# persistent package cache), which meant real disk writes on whatever node the
# pod happened to land on every 15-30 minutes. Confirmed live 2026-07-27: this was
# the actual root cause of a "flapping NodeHighIOWait" alert on k8s-2 (a Pi-class
# node whose entire root filesystem is a single, already-79%-full eMMC/SD card) —
# several of these jobs landing on the same node at the same :00/:30 minute mark
# and each reinstalling packages from scratch was what spiked local disk
# utilization to 73.7%, not the NFS server (which was confirmed idle at the same
# moment).
#
# Base is alpine/k8s, not plain alpine, specifically so kubectl comes bundled
# already matching the k3s server version — needed by health-monitor and
# pvc-usage-monitor. Rebuild + reimport (see RUNBOOK.md's image workflow) when the
# k3s version bumps (to keep kubectl in sync) or when the weekly CVE scan flags
# this image — it gets scanned like any other cluster-wide image, no special
# handling needed.
FROM alpine/k8s:1.36.8

# `apk update && apk upgrade` pulls current packages from alpine's rolling edge
# repos (this base image is NOT pinned to a fixed snapshot — see /etc/apk/repositories
# inside it, both point at .../edge/...) so OS-level CVEs (curl, c-ares, etc.) get
# picked up on every rebuild without waiting for a new alpine/k8s upstream tag.
# Re-run this Dockerfile's build (new version tag) whenever the weekly CVE scan
# flags this image, same as any other rebuild-on-CVE cycle in this repo.
# Build with `docker build --pull --no-cache`: this RUN line never changes, so a
# cached layer silently keeps last build's packages (2026-12-10: python3 stayed
# on 3.14.10 with a HIGH CVE until rebuilt without cache).
RUN apk update && apk upgrade --no-cache && \
    apk add --no-cache openssh-client curl jq python3 py3-yaml

# alpine/k8s also bundles a general-purpose k8s/AWS toolchain none of this image's
# consumers use (checked 2026-12-03, tm 32ba09dd: every consumer script needs only
# kubectl, ssh, curl, jq, bash and python3 stdlib + yaml). Those extras carried
# almost all of this image's CVEs (eksctl, kustomize, kubeconform, krew, helm +
# plugins, kubeseal, vals, aws-iam-authenticator: Go stdlib/x/net; awscli and its
# pip-installed deps plus pip's own vendored certifi/msgpack/urllib3: Python).
# Strip them so a rebuild only has to track kubectl + Alpine packages. pyyaml
# (yaml/_yaml) stays: py3-yaml consumers import it.
RUN rm -rf /usr/bin/eksctl /usr/bin/aws-iam-authenticator /usr/bin/kubeseal \
      /usr/bin/kustomize /usr/bin/kubeconform /usr/bin/vals /usr/bin/helm \
      /krew-linux_arm64 /krew-linux_amd64 /root/.krew /root/.local/share/helm /root/.cache \
      /usr/bin/aws /usr/bin/aws.cmd /usr/bin/aws_bash_completer /usr/bin/aws_completer \
      /usr/bin/aws_zsh_completer.sh /usr/bin/jp.py /usr/bin/pyrsa-* /usr/bin/rst2*.py \
      /usr/bin/rstpep2html.py /usr/bin/docutils /usr/bin/pip3* && \
    cd /usr/lib/python3*/site-packages && \
    rm -rf awscli* colorama* dateutil python_dateutil* docutils* jmespath* pyasn1* \
      rsa rsa-* six.py six-* urllib3* pip pip-* setuptools* _distutils_hack \
      distutils-precedence.pth && \
    sed -i 's|^export PATH=.*krew.*$||' /root/.bashrc 2>/dev/null; \
    true

# Sanity check: the build fails if a strip or upgrade above broke a tool the
# consumers use. kubectl is the base's own (upstream's dl.k8s.io build). If
# alpine/k8s ever lags a kubectl patch release that fixes a CVE, overlay the
# checksum-verified upstream binary here, as 1.36.8-20261210 did (tm 8d839115,
# dropped in tm c2e114b4 once alpine/k8s 1.36.8 was out).
RUN kubectl version --client && \
    python3 -c 'import yaml, json, urllib.request, sqlite3' && \
    ssh -V && curl --version >/dev/null && jq --version
