# Cluster Hygiene Checklist

The explicit, mechanically-checkable standard for manifests in this repo — the k8s-repo
equivalent of a linter's rule set. **Not auto-loaded into every session's context** (unlike
`CLAUDE.md`) precisely so it can grow without taxing every unrelated conversation — it's
consulted explicitly, at specific checkpoints:

- The periodic fleet audit (`~/projects/agents/k8s/fleet-audit-prompt.md`) walks this file
  exhaustively against every matching manifest, every run.
- The nightly upgrade specialist (`~/projects/agents/k8s/upgrade-prompt.md`) checks any
  manifest it writes or edits against this file before committing.
- Any session (automated or interactive) about to write or edit a manifest should check it too —
  `CLAUDE.md` points here for exactly that reason.

This list starts short and is meant to grow: when the audit's research pass, the upgrade
specialist, or anyone in any session finds a new durable best practice worth enforcing
repo-wide, it gets added here as a new checkable rule — not left in a task or a Discord message.
A finding that isn't captured here doesn't survive past the run that found it — see
`feedback_boyscout_or_ticket` in this machine's memory for why that distinction matters.

## Confirmed rules

**Scan `origin/main`, not whatever the local checkout happens to be.** New rule 2026-12-15. Flux image
automation, patched-refresh and the agents all push to `main` all day, so a working copy left from
the morning can be dozens of commits behind. Found live: the checkout was 21 commits behind, so
mosquitto, two Flux controller forks and isfdb-adapter looked like live images missing from git (an
apparent GitOps violation) until `git fetch` showed the manifests had already moved. Check method:
`git fetch && git status -sb` before Phase 1, `git pull --ff-only` if behind, and re-render. Pull
with `--rebase` again before every commit, since another agent may push mid-run.

**Every CronJob must set `ttlSecondsAfterFinished`.** Confirmed live 2026-07-28: 6 of the 7
CronJobs in this repo had no `ttlSecondsAfterFinished` (only `syncthing/cronjob.yaml` did), so
completed Job pods never got cleaned up on their own. This isn't just tidiness —
`trivy/trivy.yaml`'s CronJob mounts a real RWO PVC (`trivy-cache-pvc`), and stale completed pods
from it ended up pinning that PVC and blocking a later run, caught mid-way through a nightly
automated update rather than by design. Every `CronJob.spec.jobTemplate.spec` (sibling of
`template:`, not inside it) must set it.

**Value depends on the schedule frequency:**

- **Daily or less frequent** (weekly/monthly — `trivy`, `isfdb-refresh`, `os-eol-scanner`,
  `syncthing`, `pvc-usage-monitor`): `ttlSecondsAfterFinished: 604800` (7 days) — long enough to inspect a failed
  run's logs before it's swept, short enough that pods don't accumulate indefinitely.
- **Sub-daily** (every few hours or less — `nas-diskio-monitor` `*/5`, `nas-monitor` `*/15`,
  `health-monitor` `*/30`, `linkding-task-sync` `*/30`):
  `ttlSecondsAfterFinished: 3600` (1 hour). Confirmed live 2026-08-26 and again 2026-08-28 (tm
  tasks around `50cad5c2` / `d88f06c9`): with a 7-day TTL, a *single* transient failure (one slow
  SSH round-trip, one brief NAS/InfluxDB blip) leaves a Failed Job object sitting for the full
  week, and `KubeJobFailed` keeps firing that entire time even though every subsequent run — 180
  to 1000+ of them — succeeds. `failedJobsHistoryLimit` (default 1) does *not* help here: a later
  *successful* run doesn't evict the failed Job, only its TTL does. At 3600s an isolated blip
  self-clears within the hour, while a genuinely persistent failure still re-alerts via fresh
  Failed Jobs on the next scheduled run. Only safe because none of these sub-daily jobs mount an
  RWO PVC — the `trivy` PVC-pinning failure mode that motivated this rule can't occur when the
  only volumes are ConfigMaps/Secrets. A sub-daily CronJob that *does* mount an RWO PVC should
  keep 604800 and instead lengthen its schedule or fix the failure at the source.

**Live half (added 2026-12-01): no Job object may outlive its CronJob's TTL.** The TTL is copied
into each Job when it's created, so a Job created *before* its CronJob gained
`ttlSecondsAfterFinished` never gets swept. Found live 2026-12-01:
`default/syncthing-conflict-monitor-29752380`, a successful run from 2026-07-27, still present four
months later with `ttlSecondsAfterFinished` unset. Deleted directly (a completed Job; its logs had no
value). Check method: `kubectl get jobs -A -o json | jq -r '.items[] |
select(.spec.ttlSecondsAfterFinished==null) | "\(.metadata.namespace)/\(.metadata.name)"'`. Expected
hits: k3s's own `kube-system/helm-install-*` Jobs (k3s manages them, leave them). Anything owned by
a CronJob of ours is a violation: delete it once it has finished.

`successfulJobsHistoryLimit`/`failedJobsHistoryLimit` (k8s defaults: 3/1) are a different,
complementary mechanism — they cap how many Job *objects* are kept, not when the underlying pod's
resources (including PVC mounts) actually get released.

**Every container in a Deployment/StatefulSet/DaemonSet should set resource `requests`/`limits`.**
Audited repo-wide 2026-07-29 (first fleet-audit run): 21 containers across 19 manifests had no
`resources.requests`/`resources.limits` at all — `mosquitto/mosquitto`, `syncthing/syncthing`,
`modpoll/modpoll`, `wallabag/wallabag`, `librarium-db/postgres`,
`nfs-subdir-external-provisioner/nfs-subdir-external-provisioner`, `web/nginx`, `web/php`,
`freshrss/freshrss`, both `mdns-repeater` containers plus the worker's `setup` initContainer,
`homeassistant/homeassistant`, `registry/registry`, `webdav/webdav`, `influxdb/influxdb`,
`telegraf/telegraf`, `node-exporter/node-exporter`, tm's `api`/`frontend`,
`ring-mqtt/ring-mqtt`, and `linkding/linkding`. Not fixed directly this run — sizing 21 diverse
containers on a resource-constrained Pi cluster is a judgement call, not a copy-paste fix — see
`tm` task `c6e594d0` (batched, `#~upgrade`). The established pattern already used by
`librarium/api-deployment.yaml`, `librarium/web-deployment.yaml`, and
`isfdb/adapter-deployment.yaml`/`isfdb/mariadb-statefulset.yaml`: set a `cpu` **request** only (no
`cpu` limit, to avoid throttling) plus a `memory` **request and limit**, sized from real usage
(`kubectl top pod --containers`), not guessed. Re-audited 2026-08-15: one more container found
missing resources entirely, `opsimath/worker-deployment.yaml`'s `wait-for-schema` initContainer
(opsimath postdates the original 2026-07-29 sweep) — folded into `c6e594d0` rather than a new
ticket. **Check-method caveat found the same day:** `flux-system/gotk-patches.yaml` looks like a
violation on a naive per-file scan but isn't — it's a strategic-merge `Deployment` patch (only
overrides the SOPS env var/volume mount), not a full pod spec, and the container it patches
(`kustomize-controller`/`manager`) already has `resources` set in the base
`flux-system/gotk-components.yaml`. Any future per-container scan (this rule, or the probes rule
below) must diff against the *merged* spec for patch files like this one, not flag the patch file
in isolation. Re-checked 2026-09-15 (restricted to `git ls-files` — i.e. tracked, live manifests
only, excluding the `.gitignore`d inactive experiments under `nfs/old/`, `resilosync/`,
`magic-mirror/`, `home-assistant/src/templates/`, `indi-allsky/`): still exactly the same 21
containers across the same 19 manifests as 2026-08-15 — no drift, `tm` task `c6e594d0` still
accurate as filed. Re-checked 2026-10-01: still 21 containers / 19 manifests (19 regular + the
`mdns` `setup` and opsimath `wait-for-schema` initContainers) — but note the *composition* has
shifted from the original list: `librarium-db/postgres` and the master `mdns-repeater` are gone
(both removed 2026-08-22), so the `librarium/*` files cited above as the "established pattern"
no longer exist — use `isfdb/adapter-deployment.yaml`/`isfdb/mariadb-statefulset.yaml` or
`opsimath/` as the reference instead. Task `c6e594d0` (`§wait`, now correctly untagged) still
covers the gap. Re-checked 2026-10-15: same 21 containers / 19 manifests, no drift. Re-checked 2026-11-01: **20
containers / 18 manifests**. `nfs-subdir-external-provisioner` was fixed (`aa2a930`), the unreferenced
`monitoring/node-exporter.yaml` was deleted, and `system-upgrade-controller` is new (vendored in
`system-upgrade/upstream/`, so its fix belongs in that directory's kustomize patches). Noted on `c6e594d0`.
Re-checked 2026-11-15: same 20 / 18, no drift. The new `mg-reporting/` (2026-11-10) sets resources on both its
worker and Postgres containers. Re-checked 2026-12-01 on the *rendered* output of every per-app Kustomization
(`kubectl kustomize <spec.path>`, which also settles the patch-file caveat above): **19 containers / 17
manifests**. `system-upgrade-controller` is no longer missing them. The apps added since (`allsky/`,
`birdbox/`, `predbat/`, `home-energy/`) all set resources. `c6e594d0` still covers the rest. Re-checked 2026-12-15:
**16 containers / 15 workloads** (`nfs-subdir`, `modpoll`, `webdav`, the `mdns-repeater` container and
`system-upgrade-controller` are off the list; the `mdns` `setup` initContainer is still on it). Noted on `c6e594d0`.

**No orphaned PVCs** (Bound, but no owning workload *and* no manifest reference anywhere in this
repo). Audited repo-wide 2026-07-29: every Bound PVC was cross-checked against every manifest in
the repo (StatefulSet `volumeClaimTemplates`-derived PVCs verified against their owning
StatefulSet, not just grepped by name). Found `default/resiliosync-config-pvc` and
`default/resiliosync-data-pvc` — 1Gi each, `Retain` reclaim policy, created 2023-03-14, zero
references anywhere in the repo — leftover from Resilio Sync, which `syncthing/` replaced (commit
`a2b244a`) over three years ago. This is exactly the openhab situation from 2026-07-28 (commit
`d48bb1d`), caught reactively by a usage alert rather than proactively — which is why this rule
exists. Not deleted directly this run: PVC/PV deletion is a data-deletion decision, ticketed
instead as `tm` task `776f5af9` (untagged, human-review-only). Re-checked 2026-09-15: both PVCs
still Bound, still unreferenced, task `776f5af9` still open — no change. Check method for future audits:
`kubectl get pvc -A -o json`, then for each Bound PVC not generated by a StatefulSet
`volumeClaimTemplate`, grep the repo for its name — zero hits means orphaned. **Check-method
caveat found 2026-09-15:** this flagged
`monitoring/prometheus-kube-prometheus-stack-prometheus-db-prometheus-kube-prometheus-stack-prometheus-0`
as a false positive — it's generated dynamically by the Prometheus Operator from the `Prometheus`
CR's own `volumeClaimTemplate` (not a StatefulSet this repo authors directly), so it has no
`ownerReferences` a naive check recognizes and no literal name match in any manifest, yet is
actively Bound to a `Running` pod. Before treating a no-owner, no-name-match PVC as orphaned,
confirm no `Running` pod currently has it mounted (`kubectl get pod -A -o json` cross-referenced
by volume claim name) — a live mount means "operator-managed", not "orphaned", regardless of what
grep finds. Re-checked 2026-10-15, 2026-11-01, 2026-11-15, 2026-12-01 and 2026-12-15: only the two `resiliosync-*` PVCs flagged, `776f5af9` still open.
(`monitoring/trivy-cache-pvc` is unmounted between weekly runs but referenced by `trivy/trivy.yaml`: not orphaned.)
Grep only `*.yaml` for the name: this file itself names the two PVCs, so a whole-repo grep reports them as referenced.

**Every `imagePullPolicy: Never` entry should have an explicit comment explaining why** it's on
that pattern instead of the local registry (`registry/`, `127.0.0.1:30500`). Audited repo-wide
2026-07-29: **zero** manifests in the repo use `imagePullPolicy: Never` — every custom/forked
image (`mdns-repeater`, `isfdb-mirror`, `librarium-api`/`librarium-web` (since removed), `mosquitto`, `modpoll`,
`home-assistant`, `telegraf`, `ring-mqtt`, `trivy`, `botkube`, the Flux controllers,
`k8s-toolbox`) has fully migrated to the local registry with `imagePullPolicy: IfNotPresent`.
CLAUDE.md's per-service notes and the `registry/` row were stale (still described several of
these as `ghcr.io/...`/`imagePullPolicy: Never`) and were corrected this run. Rule kept active as
a regression guard, not because there's currently anything to fix — if a future manifest
reintroduces `Never` without a comment, that's the violation to catch.

**Every top-level app directory in the root `kustomization.yaml` must be documented in
`CLAUDE.md`**: a row in Actively Deployed Services, its ingress hostname(s) (if any) in Key
Ingress Hostnames, its `*-secret.yaml` file(s) (if any) in Secrets Management, and an entry in
Directory Structure Notes. Found live 2026-07-29 (first fleet-audit run): `freshrss/`, `linkding/`,
and `wallabag/` — three fully-deployed, actively-running services (added 2026-07-24, per commits
`7e62573`/`ee04d6a`) — were completely absent from all four of those CLAUDE.md sections, and
`botkube/`'s secret (`botkube-secret.yaml`) and Directory Structure Notes entry were missing too
despite the service itself having a table row. This violates GitOps Principle 4 ("this directory
must be sufficient to rebuild the cluster from scratch") — an undocumented namespace doesn't get
rebuilt from reading CLAUDE.md alone. Fixed directly this run (pure additive documentation, no
manifest risk). Check method for future audits: diff the directory list in root
`kustomization.yaml`'s `resources:` against the namespace column of CLAUDE.md's Actively Deployed
Services table, and diff `find . -name '*-secret.yaml'` against CLAUDE.md's Secrets Management
list. Re-exercised 2026-09-01: `nas-diskio-monitor/` (added 2026-08-23, tm task `50cad5c2`) was
live and in the root `kustomization.yaml` but absent from the Actively Deployed Services table,
the Secrets Management list (its own `nas-diskio-ssh-key` secret), and Directory Structure Notes —
same class as the freshrss/linkding/wallabag gap. Fixed directly (commit `d32243f`). Also found
the same run: the Directory Structure Notes line for `home-assistant/` still listed a "cleanup
CronJob" that no longer exists in the manifests — corrected in the same commit.

**Check method changed 2026-10-01:** the root `kustomization.yaml` no longer lists app directories
at all — since the per-app Flux Kustomization cutover (tm `9db56d2e`) it holds only
`flux-system/` + `kustomizations/`. The authoritative app list is now
`kustomizations/kustomization.yaml`'s `resources:` (one `kustomizations/<app>.yaml` per app, each
with `path: ./<app>`) — diff *that* against CLAUDE.md. Re-checked 2026-10-01 against all 31
per-app Kustomizations: every one appears in Directory Structure Notes, and every tracked
`*-secret.yaml` (15) is in Secrets Management. `coredns/`, `dashboards/`, and `traefik/` have no
Actively Deployed Services row, which is **not** a violation: they're config-only directories (a
CoreDNS override ConfigMap, Grafana dashboard ConfigMaps, a k3s `HelmChartConfig`) with no
workload of their own, and are documented in Directory Structure Notes (and Traefik
Customization) instead.

**The reverse direction is checked too: `CLAUDE.md` and `RUNBOOK.md` must not carry live
instructions for app directories that no longer exist.** Found 2026-10-01: `librarium/` was
removed from the repo and cluster 2026-08-22 (deleted inside the unrelated commit `852a6fe`),
but `RUNBOOK.md` still had two full sections ("Librarium" and "Librarium local fork images")
walking a from-scratch rebuild through five manifests that no longer existed. CLAUDE.md's own
mentions were already phrased as history ("permanently removed … see git history") and are fine.
Fixed directly (commit `3245c82`). Check method: extract every backticked `<dir>/…` path from
both files (regex `[a-z0-9-]+/[A-Za-z0-9._/-]*` between backticks) and flag any whose top-level directory
doesn't exist in `git ls-files`. Most hits are false positives: in-cluster `namespace/name`
references, GitHub `owner/repo` slugs, and non-repo paths like `config/master.key`. Only a
missing *app directory* that's described as current state is a violation.

**The cluster's k3s / Kubernetes control-plane version must not be past upstream End of Life.**
New rule 2026-09-01 (Phase 2 research pass). Check method: `kubectl get nodes -o
jsonpath='{.items[0].status.nodeInfo.kubeletVersion}'` gives the k3s/k8s version (e.g.
`v1.32.13+k3s1`); cross-check the `1.MINOR` line against the Kubernetes release support window
(`https://kubernetes.io/releases/` — each minor gets ~14 months, roughly 12 months of patches +
2 months maintenance). Found live 2026-09-01: the fleet runs `v1.32.13+k3s1`, and Kubernetes
1.32 reached upstream EOL on **2026-02-28** (v1.32.13 being its final patch) — so the control
plane had been running an EOL, no-further-security-fixes k8s version for ~6 months with nothing
in this checklist prompting the check. This is the control-plane analogue of the host-OS EOL gap
that `os-eol-scanner/` was built to close (`tm` task `b914610a`), and of the
`ttlSecondsAfterFinished` gap — a slow-moving liability that no single CVE task surfaces as
"you are unsupported." Not a mechanical fix — a k3s minor-version jump crosses every node and
needs a human-scheduled window. Already tracked as `tm` task `24344397` (`§wait`,
`~k3s-upgrade`, `!1`, `+cli.claude-code.k8s`) — that task's assignee was also added this run
(it was ownerless/orchestrator-invisible). Future audits: if this task is still open/wait and
the running version is still EOL, note it in the report; if it's been closed but the version is
still EOL, that's a new finding. Re-checked 2026-09-15: still `v1.32.13+k3s1`, still EOL, task
`24344397` still `§wait` — no change, noted in report only. Re-checked 2026-10-01: same — all
four nodes `v1.32.13+k3s1`, `24344397` still `§wait`. Re-checked 2026-10-15: same. The v1.33–v1.36
removals (gitRepo volumes, kube-proxy IPVS mode, Service `externalIPs`, v1 `Endpoints`, and k3s's
Traefik chart v40 `kubernetesIngressNginx` provider rename) were checked against the repo, and none
apply. Recorded as a note on `24344397`. Nodes now run Ubuntu 26.04 / kernel 7.0
(cgroup v2 by default) with containerd 2.1.5, so the cgroup-v1/containerd-1.x removals in recent
k8s minors shouldn't block the jump. See the deprecated-API rule below for the other pre-upgrade
check. **Resolved 2026-10-24:** upgraded v1.32.13 → v1.33.13 → v1.34.12 → v1.35.9 → **v1.36.5+k3s1** via system-upgrade-controller (Kubernetes 1.36 EOL 2027-06-28), `24344397` closed. The declared version now lives in `k3s-upgrade/plans.yaml`; check that file *and* `kubectl get nodes` against endoflife.date. Re-checked 2026-11-01: compliant. v1.36.5+k3s1 is still k3s's `stable` channel; 1.37 is out, but there's no EOL pressure yet.
Re-checked 2026-11-15: still compliant (all four nodes `v1.36.5+k3s1`). The `stable` channel has moved to
`v1.37.2+k3s1`, and `v1.36.6+k3s1` was released 2026-11-03. It bundles Traefik 3.7.15 and klipper-helm/helm-controller
v0.17.9, which addresses most of the bundled-image CVEs in `c2c2b99f` (noted there). Check the channel with
`curl -s https://update.k3s.io/v1-release/channels | jq -r '.data[] | "\(.name) \(.latest)"'`.
Re-checked 2026-12-01: still compliant, all four nodes and `k3s-upgrade/plans.yaml` on `v1.36.5+k3s1`. The channels
are unchanged since 2026-11-15 (`v1.36` → `v1.36.6+k3s1`, `stable` → `v1.37.2+k3s1`), and the patch bump is still
tracked on `c2c2b99f`.
Re-checked 2026-12-15: still compliant (all four nodes and both Plans on `v1.36.5+k3s1`). Channels: `v1.36` ->
`v1.36.7+k3s1`, `stable` -> `v1.37.3+k3s1`. v1.36.7 also bumps CoreDNS, metrics-server and klipper-helm (noted on
`c2c2b99f`). The CAs still expire 2031-05-25.

**Every app namespace should have an explicit answer on network segmentation, even if the answer
is "not yet."** New rule 2026-09-15 (Phase 2 research pass). Check method: `git grep -l "kind:
NetworkPolicy"` — anything other than `flux-system/gotk-components.yaml` (Flux's own
bootstrap-managed policy) means an app namespace has one. Found live 2026-09-15: zero
`NetworkPolicy` objects exist for any app namespace — Kubernetes networking is fully open by
default fleet-wide, any pod can reach any other pod/Service across every namespace. Not a
mechanical fix: a default-deny policy risks breaking real cross-namespace traffic this fleet
relies on (Prometheus scraping every namespace, `epigone`'s cross-namespace IngressRoute to
`home-assistant`, `opsimath`→`isfdb-adapter`) unless carefully scoped first, and this is a trusted
single-tenant homelab, not the multi-tenant environment NetworkPolicy mainly protects — same class
of security-posture judgement call as Pod Security Admission above. Ticketed as `tm` task
`eba39725` (untagged, human-review-only, `+cli.claude-code.k8s`) rather than adopted directly.
Future audits: if this task is still open and still zero NetworkPolicies exist, note it in the
report; if it's been closed but the gap is unaddressed, that's worth a fresh look. Re-checked
2026-10-01, 2026-10-15, 2026-11-01, 2026-11-15 and 2026-12-01: still only Flux's three bootstrap policies, `eba39725` still open. No change.

**Every Deployment/StatefulSet/DaemonSet must include the soft worker-preference node affinity**
from CLAUDE.md's Scheduling Constraints section (or, for a DaemonSet that must run on every node
including the master, the documented toleration — or a *stricter* hard
`requiredDuringSchedulingIgnoredDuringExecution` exclusion of the control-plane role, which
satisfies the same intent). Audited repo-wide 2026-07-29 (first time this pre-existing CLAUDE.md
rule has actually been checked mechanically): full compliance across every
Deployment/StatefulSet/DaemonSet in the repo. `mdns/worker-daemonset.yaml` uses a hard `required`
control-plane exclusion rather than the literal soft-preference block, which is stricter than the
rule asks for and was treated as compliant, not a violation. No fix or ticket needed — recorded
here so the next audit doesn't have to re-derive the check from prose. Re-checked 2026-08-15:
`flux-system/gotk-components.yaml`/`gotk-patches.yaml` (the Flux bootstrap controllers themselves
— `helm-controller`, `image-automation-controller`, `image-reflector-controller`,
`kustomize-controller`, `notification-controller`, `source-controller`) have no affinity or
toleration and were checked but are **not** a violation: CLAUDE.md's Scheduling Constraints rule
is explicitly scoped to "**user workloads**", and these are Flux's own auto-generated bootstrap
manifests (`CLAUDE.md`: "do not edit manually"), not something this repo authors. They also
physically cannot land on the control plane regardless — the control-plane taint alone blocks any
pod lacking an explicit toleration, which none of these set. Recorded here so a future audit
doesn't re-flag `flux-system/` as an affinity gap.

**Every `Ingress` must set `spec.ingressClassName`, never the deprecated
`kubernetes.io/ingress.class` annotation.** Found and fixed repo-wide 2026-07-29 (Phase 2 research
pass): 10 `Ingress` objects across 9 manifests, plus the Grafana ingress values in
`prometheus/helmrelease.yaml`, still used the long-deprecated annotation instead of the field —
this repo already used the modern field consistently for every Tailscale-backed ingress
(`ingressClassName: tailscale`), so these were pure stragglers. Same-behavior swap (Traefik treats
both identically), fixed directly rather than ticketed. **Check-method caveat found 2026-09-15:**
a naive `grep -rl "kind: Ingress"` also matches `kind: IngressRoute` (Traefik's own CRD,
`traefik.io/v1alpha1`, used by `epigone/ingressroute.yaml`) — that object type has no
`ingressClassName` field at all (routing is implicit via `entryPoints`, not an ingress class), so
it is not a violation. Match on `^kind: Ingress$` (exact line), not a substring, in future audits.

**Namespaces that run privileged/`hostNetwork` workloads should be a conscious, documented
exception, not a default.** Checked live 2026-07-29 (Phase 2 research pass): only
`mdns/master-daemonset.yaml` and `mdns/worker-daemonset.yaml` (both `default` namespace) set
`privileged: true`/`hostNetwork: true` anywhere in the repo — CLAUDE.md's home-assistant row
incorrectly claimed `hostNetwork` too (corrected same run). Re-checked 2026-09-01:
`mdns/master-daemonset.yaml` was removed 2026-08-22 in the flat-network migration, so
`mdns/worker-daemonset.yaml` is now the *only* privileged/`hostNetwork` workload in the repo —
still `default` namespace, still the documented mDNS-relay exception. Whether to formally adopt Pod Security
Admission (`pod-security.kubernetes.io/enforce` namespace labels — the GA replacement for the
long-removed PodSecurityPolicy) to make this an enforced boundary rather than an implicit one is a
security-posture decision, not a mechanical fix: ticketed as `tm` task `403129f3` (untagged, human-review-only)
rather than adopted directly, since this is a trusted single-tenant homelab and blast-radius
tradeoffs need a human call, not a default-on assumption. **Scope caveat found 2026-11-01:** a repo
scan only sees what the repo authors. Check live too (`kubectl get pod -A -o json`, filter on
`hostNetwork` and `securityContext.privileged`). Live, the other exceptions are chart- and
operator-generated: `tailscale/ts-k8s-connector-*` (privileged), the kube-prometheus-stack
node-exporter (`hostNetwork`), and the k3s-upgrade Plan Jobs (privileged by design, see CLAUDE.md). All
expected; `mdns/worker-daemonset.yaml` is still the only repo-authored one.

**Every container in a Deployment/StatefulSet/DaemonSet should set a `readinessProbe` and/or
`livenessProbe`.** Audited repo-wide 2026-08-15 (Phase 2 research pass, new rule this run): 17 of
36 live containers had neither probe set at all — `freshrss/freshrss`,
`home-assistant/ha-deployment.yaml`'s `homeassistant`, `linkding/linkding`, both `mdns-repeater`
containers, `monitoring/node-exporter.yaml`'s `node-exporter`, `monitoring/telegraf.yaml`'s
`telegraf`, `mosquitto/mosquitto`, `nfs/template.yaml`'s `nfs-subdir-external-provisioner`,
`opsimath/worker-deployment.yaml`'s `opsimath-worker`, `ring-mqtt/ring-mqtt`,
`solar/modpoll.yaml`'s `modpoll`, `syncthing/syncthing`, `wallabag/wallabag`, `webdav/webdav`,
and both `website/nginx.yaml` containers (`nginx`, `php`). Without either probe, k8s has no signal
that a hung-but-running container should be restarted (no liveness) or pulled out of Service
rotation (no readiness) — confirmed as a real gap on roughly half the fleet's workloads, not
hypothetical. Not fixed directly this run: probe design is per-workload (HTTP app vs. MQTT broker
vs. Modbus poller vs. UDP relay share no common shape), the same judgement-call class as the
resources rule above — ticketed as `tm` task `cb71bb32` (batched, `#~upgrade`). The established
pattern already used by `isfdb-adapter`, `librarium-api`/`librarium-web`,
`opsimath-web`/`opsimath-cover-compare`, `tm` `api`/`frontend`, `registry`, `influxdb`, and
the `flux-system` controllers themselves: `httpGet` against the app's own health endpoint for HTTP
services; `librarium-db/postgres`, `isfdb-db/mariadb`, `opsimath-db/postgres` use `exec`
(`pg_isready`/equivalent) for DB StatefulSets. Same check-method caveat as the resources rule:
`flux-system/gotk-patches.yaml`'s `kustomize-controller` looks like a violation on a naive scan
but isn't — its probes are already set in the base `gotk-components.yaml`. **Second check-method
caveat found 2026-09-15:** init containers (e.g. `opsimath/worker-deployment.yaml`'s
`wait-for-schema`) should not be flagged by this rule — they run to completion and exit, so
neither `readinessProbe` nor `livenessProbe` is meaningful for them; only the resources rule above
applies to init containers, not this one. Re-checked 2026-09-15 (tracked files only, init
containers excluded): still exactly the same 17 containers across 16 manifests as 2026-08-15 — no
drift, `tm` task `cb71bb32` still accurate as filed. **Corrected 2026-10-01:** the real count is
**16 containers across 15 manifests** — the 2026-09-15 re-check miscounted, since the master
`mdns-repeater` (one of the original 17) was removed 2026-08-22 with `mdns/master-daemonset.yaml`.
No new violations; `cb71bb32` covers the remaining 16 (its "17/16" title is one stale). Same
`librarium-*` caveat as the resources rule: those reference manifests no longer exist.
Re-checked 2026-10-15: same 16 / 15, no drift. Re-checked 2026-11-01: still 16 / 15, but the
composition changed: `node-exporter` went (manifest deleted, it was never deployed) and
`system-upgrade-controller` came in. Noted on `cb71bb32`. Re-checked 2026-11-15: **17 / 16**. The one new
violation is `mg-reporting/worker-deployment.yaml`'s `mg-reporting-worker` (added 2026-11-10, `5e5d75b`). It's a
worker-only Solid Queue supervisor with no HTTP port, the same shape as `opsimath-worker`, so both should get
the same exec-style probe. Folded into `cb71bb32` (title and notes updated) rather than a new ticket. When
adding any new worker-only Deployment, decide on its probe at creation time rather than leaving it for this
rule to catch. Re-checked 2026-12-01 (rendered Kustomizations): same 17 / 16, no drift. Re-checked 2026-12-15: **16 containers / 15
workloads**; `webdav` dropped off with its v6 move. Noted on `cb71bb32`. `allsky/`, `birdbox/` and
`predbat/` all set probes, and no exec probe anywhere has `timeoutSeconds` under 5.

**No manifest may use a deprecated API version, and the live apiserver must report no
deprecated-API traffic.** New rule 2026-10-01 (Phase 2 pass). Currently fully compliant, so it's
kept as a regression guard. It matters most right before the pending k3s
1.32 → 1.36 jump (`tm` `24344397`), since anything still on a deprecated version at that point
risks becoming a removed one. Two halves, both mechanical:

1. **Live traffic:** `kubectl get --raw /metrics | grep '^apiserver_requested_deprecated_apis'`
   must print nothing. Each series names the group/version/resource some client (a controller, a
   Helm chart, or a manifest Flux applies) is still calling. Checked 2026-10-01: zero series.
2. **CRD versions in the repo:** list deprecated served versions with
   `kubectl get crd -o json | jq -r '.items[] | .metadata.name as $n | .spec.versions[] |
   select(.deprecated==true) | "\($n) \(.name)"'`, then confirm no tracked manifest uses any of
   them (`git ls-files '*.yaml' | xargs grep -h '^apiVersion:' | sort | uniq -c`). Checked
   2026-10-01: deprecated versions exist for the Flux `image.toolkit.fluxcd.io/v1beta2` and
   `notification.toolkit.fluxcd.io/v1beta2` kinds and the Gateway API `BackendTLSPolicy`
   `v1alpha3`. The repo uses only `image.toolkit.fluxcd.io/v1` and
   `notification.toolkit.fluxcd.io/v1beta3` (the current storage version for `Alert`/`Provider`),
   and no Gateway API objects. Compliant. Rechecked 2026-10-07, after the Flux v2.9.6 upgrade
   (`9f8a502`): the Flux `v1beta2` versions are gone from the CRDs entirely, and the only
   deprecated version left is `BackendTLSPolicy` `v1alpha3` (`served: false`). Rechecked
   2026-10-15: unchanged, and both halves are still clean. Rechecked 2026-11-01: halves 1 and 2 both
   changed, see below.

Fix for any future violation: bump the manifest's `apiVersion` to the CRD's current
`storage: true` version, checking the upstream migration notes for field renames first. This is
a single-manifest fix when the schema is unchanged; ticket it if fields moved. A hit in
half 1 that isn't explained by a repo manifest usually means a Helm chart or controller is too
old, which is upgrade-shaped work (`#~upgrade`).

**Half 1 is not literally "must print nothing" any more (2026-11-01).** The gauge means "requested at
least once since this apiserver started", and it never clears until k3s restarts, so a hit alone
proves nothing. Before acting, confirm the traffic is current:
`rate(apiserver_request_total{group=...,resource=...,version=...}[6h])` in Prometheus. Found
live 2026-11-01, three series:
- `endpoints` v1: deprecated in Kubernetes 1.33, with an empty `removed_release`. Not actionable by
  itself. Consumers include the Prometheus stack, whose upgrade is tracked in `1b232a78`. Ignore this
  series unless `removed_release` is ever set.
- `notification.toolkit.fluxcd.io` `alerts`/`providers` v1beta3: `APPLY`/`GET` stopped with the
  move to `v1` (`ad37bab`, 2026-10-28), which is what half 2 cares about. A low-rate `WATCH` on
  v1beta3 was still running on 2026-11-01 from a client not identified here (no apiserver audit
  log). Recorded on `4834c34f`, whose `storedVersions` cleanup is what retires v1beta3.

Half 2 on 2026-11-01: `alerts`/`providers` v1beta3 are now deprecated-but-served and every tracked
manifest uses `v1`, so it's compliant. The Gateway API deprecated versions are all `served: false`.

Re-checked 2026-11-15: half 1 now shows only the `endpoints` v1 series (`removed_release` still empty). The
notification v1beta3 series are gone. The gauge resets when the apiserver restarts, and master rebooted
2026-11-12, so nothing has requested v1beta3 since then. The unidentified `WATCH` client noted above has
stopped. Half 2 is unchanged and compliant. Re-checked 2026-12-01: same. Half 1 shows only `endpoints` v1. In half 2,
the deprecated versions are Flux `alerts`/`providers` v1beta3, which are served but unused because the repo is on `v1`,
plus Gateway API alpha versions, all `served: false`.

**No deployed image may use a floating/mutable tag.** New rule 2026-10-15 (closes `tm` task
`c479debe`). Every `image:` in a tracked manifest, and every image tag set in HelmRelease
values, must match `^v?[0-9]+\.[0-9]+(\.[0-9]+)*` (at least MAJOR.MINOR, tightened 2026-11-01, with
the full version where upstream publishes one; an optional `-patched`/`-lsNNN`-style suffix after the
numeric version is fine). `latest`, `latest-patched`, `debug`, `dev`, `local`, a bare
major (`registry:2`, `mariadb:11`), or a bare image with no tag are all violations. This is the global versioned-tag rule from the user's
`CLAUDE.md`, checked mechanically here. A floating tag defeats the reconcile-scanner's
version comparison (`trivy/patched-images.yaml` `upstream_image`; `discover.sh` skips unparseable
tags) and hides what's actually deployed. It also lets an `IfNotPresent` node cache silently
serve a stale image (see `f38e4a07`). How `crane:debug` went unnoticed in `trivy/trivy.yaml`
until a CVE flagged it (fixed `cebac68`) is why this rule exists. Check method:
`git grep -n -E 'image: ' -- '*.yaml' ':!flux-system/gotk-components.yaml'` and flag any tag that
isn't numeric. Strip the registry host's `:30500` port before matching, since a naive
`:[0-9]+` regex wrongly passes `127.0.0.1:30500/foo:latest-patched`. Also cross-check live with
`kubectl get pods -A -o jsonpath='{range .items[*]}{range .spec.containers[*]}{.image}{"\n"}{end}{end}' | sort -u`.
Exempt: `ImageRepository.spec.image` in `flux-system/*-image-automation.yaml` (a repo to watch,
not a deployed tag), and `upstream_image` entries in `trivy/patched-images.yaml` (tracked per-fork
under the tasks below). Found live 2026-10-15:
- `webdav/deployment.yaml`: `ghcr.io/hacdias/webdav:latest`. Fixed directly by pinning to
  `v5.16.0`, the tag whose digest (`sha256:fcde257b…`) matched the running pod exactly, so
  there's no behaviour change. Note that `:latest` had already moved on to v5.17.1 upstream. Any
  bump past v5.16.0 is a separate, deliberate upgrade.
- `mdns/worker-daemonset.yaml`: `127.0.0.1:30500/mdns-repeater:latest-patched`. Already
  ticketed as `f9bd4e02`. Fixed 2026-12-06 (tm `05dee637`): rebuilt from source on Alpine 3.25,
  pinned to `1.20261206.0032`.
- `ring-mqtt/ring-mqtt.yaml`: `127.0.0.1:30500/ring-mqtt:latest-patched`. Already ticketed as
  `6892ffca`.

Re-checked 2026-11-01 (tm `bfb9d647`, found by the upgrade specialist): upstream retags a bare major
on every release, so it's as mutable as `latest`, and the old regex passed it.
- `isfdb/mariadb-statefulset.yaml`: `mariadb:11`. Pinned to `11.8.9`, the running version. No tag's
  digest matched the running pod (`sha256:2439dcd7…` is an older build of 11.8.9), so the rollout
  also picked up upstream's current 11.8.9 rebuild.
- `registry/deployment.yaml`: `registry:2`. Tracked in `092fd102`, which replaces its EOL base.
- `mdns-repeater` and `ring-mqtt` `latest-patched`: unchanged, still `f9bd4e02` and `6892ffca`.

**Check-method caveat found 2026-11-15:** some images are now pinned as `tag@sha256:<digest>`
(`monitoring/telegraf.yaml` `telegraf:1.40.3@sha256:…`, `website/nginx.yaml` `php:8.4.27-fpm@sha256:…`). This is
compliant, and stricter than a bare tag. Strip any `@sha256:…` suffix *before* splitting on the last `:`. Otherwise
the digest's hex is read as the tag and a naive scan flags these as false positives. Re-checked 2026-11-15: still
only `mdns-repeater`/`ring-mqtt` `latest-patched` and `registry:2`, all ticketed as above. The tag values in
HelmRelease `image.registry`/`repository`/`tag` blocks (grafana, k8s-sidecar, botkube, tailscale; promtail until its 2026-12-12 retirement) are
all versioned. Re-checked 2026-12-01: still only those three (`f9bd4e02`, `6892ffca`, `092fd102`). Every
`127.0.0.1:30500/` image in use (22, live pods + rendered manifests + HelmRelease values) returned 200 from the
registry; every `patched_image` is deployed; every `$imagepolicy` marker has a policy and vice versa.
2026-12-02: `ring-mqtt` pinned to `5.9.3-patched-20261202` on upstream `5.9.3` (tm `b7ee3bd6`, closes `6892ffca`);
`mdns-repeater` `latest-patched` and `registry:2` remain.
Re-checked 2026-12-15: **fully compliant**, no floating tag anywhere (rendered manifests, live pods, HelmRelease
values). `mdns-repeater` is on `1.20261206.0032` and the registry on `registry:3.1.4`. All 32 `127.0.0.1:30500/`
images in use returned 200; every `patched_image` is deployed; every `$imagepolicy` marker matches a policy.

The fix for a third-party image is to pin to the version tag whose digest matches what's
currently running (compare `kubectl get pod … -o jsonpath='{..imageID}'` against the registry's
`Docker-Content-Digest` per tag). For a locally built fork, rebuild and push under a versioned tag
(`<upstream-ver>-patched`), then update both the manifest and `trivy/patched-images.yaml`.

**Every tracked manifest must be reachable from a Flux Kustomization.** New rule 2026-11-01. A
`*.yaml` file that no `kustomization.yaml` includes is never applied, but it still reads as live
config and pollutes every scan. Found live: `monitoring/node-exporter.yaml`, a whole DaemonSet that
wasn't in `monitoring/kustomization.yaml` and wasn't running (the live node-exporter comes from
kube-prometheus-stack). It had been counted in the resources and probes rules since they were
written, and it was the one affinity-rule hit this run. Deleted directly, it's in git history.
Check method: walk `resources`/`patches`/`components` from each `kustomizations/*.yaml`
`spec.path`, then diff against `git ls-files '*.yaml'`. Expected leftovers: `.sops.yaml` and
`trivy/patched-images.yaml` (a `configMapGenerator` input, not a manifest), plus, since 2026-11-29,
`.github/dependabot.yml` and `.github/workflows/*.yml` (GitHub config, not manifests). Re-checked
2026-12-01: nothing else unreachable. Inactive manifests
belong in `.gitignore` (GitOps Principle 5), not tracked.

**Every `127.0.0.1:30500/...` image in use must actually exist in the registry.** New rule
2026-11-01. The local-registry tag is pulled with `IfNotPresent`, so a running pod proves nothing: a
node's containerd cache hides a missing image until a pod lands on a node without it. Found live:
`127.0.0.1:30500/botkube:v1.14.0-patched` returned 404, most likely lost in the 2026-09-06 prune
recovery (not confirmed). It was cached on `k8s-1`/`k8s-3` only, so a reschedule to `k8s-2` would
have hit `ImagePullBackOff`. Fixed directly by pushing the Mac's cached copy after confirming that its
layers and build time matched the node image, then pulling it on `k8s-2`. Check method: collect every
`127.0.0.1:30500/` image from live pods, workload specs, and tracked manifests (including HelmRelease
`registry`/`repository`/`tag` values), then `curl` each
`http://192.168.0.81:30500/v2/<name>/manifests/<tag>` with OCI index, Docker manifest-list, and v2
`Accept` headers. Anything but 200 is a violation. Rebuild from `trivy/patched-images/<name>/` if
no cached copy exists. Compare diff IDs, not image IDs: Docker Desktop's ID differs from
containerd's for the same image.

**`trivy/patched-images.yaml` `patched_image` must equal the image actually deployed.** New rule
2026-11-01. `trivy/trivy.yaml` keys forks on this exact string (`patched_by_image`), so a stale value
makes the fork invisible to fork-aware scanning. Found live: `ring-mqtt` and `botkube` still said
`ghcr.io/ennui2342/...` from before the registry migration. Both fixed directly. Check method:
every `patched_image` must appear in a tracked manifest or a HelmRelease image value. `influxdb:1.8.0`
is a tracked non-fork entry and passes.

**Exec probes on NFS-backed databases must set `timeoutSeconds`, never the 1s default.** New rule
2026-11-01 (from `e8934151`). An exec probe that spawns a client on a Pi-class node over NFS can
exceed 1s under ordinary latency, and a timed-out liveness probe restarts the database. That happened
to `librarium-db` (51 restarts) and is why `opsimath-db` uses 15s. Found live:
`isfdb/mariadb-statefulset.yaml` had both probes on the default. Fixed directly (`timeoutSeconds:
15`, matching `opsimath/postgres.yaml`). Check method: list every `exec` probe in a
Deployment/StatefulSet, flag any with `timeoutSeconds` unset or below 5.

**The Mac kubeconfig's client certificate must have more than 60 days left.** New rule 2026-11-01
(Phase 2 pass). Certificate expiry isn't a manifest property, but this one takes out every
automated specialist at once. Found live: `/Volumes/SSD/sync/secure/kubeconfig` embeds the k3s
`system:admin` cert, which expires 2027-03-09, and nothing tracked that. k3s renews its own leaf
certs on restart, but that doesn't update the Mac's copy. Check method: `kubectl config view --raw
--minify -o jsonpath='{.users[0].user.client-certificate-data}' | base64 -d | openssl x509 -noout
-enddate`. Ticketed as `tm` task `9da1734f`. Re-checked 2026-11-15: 114 days left, compliant. k3s renewed
`client-admin.crt` on master to 2027-11-12 at the 2026-11-12 reboot, so the stale Mac copy can be refreshed now
(noted on `9da1734f`). Re-checked 2026-12-01: 98 days left (expires 2027-03-09), still compliant, but it crosses
the 60-day line on 2027-01-08. `9da1734f` is still open: refresh the Mac copy before then. Re-checked 2026-12-15: 84 days left, still compliant;
`9da1734f` still open, and the 60-day line is 2027-01-08, before the next-but-one audit.

**The k3s cluster CAs must have more than 1 year left.** New rule 2026-11-15 (Phase 2 pass). k3s renews its leaf
certs automatically, but never the CAs that sign them. Expired CAs take down every node, kubelet and kubeconfig at
once, and recovering from that is harder than rotating beforehand. Found live: `client-ca`, `server-ca`,
`peer-ca` and `request-header-ca` all expire **2031-05-25** (created 2021-05-27, 10-year validity), so this is
currently compliant and kept as a long-horizon guard. Check method: `ssh ubuntu@k8s.local 'sudo sh -c "for f in
/var/lib/rancher/k3s/server/tls/*ca*.crt; do openssl x509 -noout -enddate -in \$f; done"'`. Fix, once under 1
year: `k3s certificate rotate-ca` (see the k3s docs on CA rotation), human-scheduled since it restarts every
node. Ticket it rather than doing it inline. Also, `client-cloud-controller.crt` in that directory expired
2026-03-30. It's a stale leftover (k3s now uses `client-k3s-cloud-controller.crt`, renewed to 2027-11-12) and is
not a violation: exclude it from leaf-cert checks.

**Image tags cited in `CLAUDE.md`/`RUNBOOK.md` must match what's deployed.** New rule 2026-11-15, an extension
of the docs rules above. The service table quotes exact fork tags so a reader knows what's running, and a
stale one misleads anyone rebuilding from the docs. Found live: CLAUDE.md's `wallabag` row still said
`wallabag:2.6.14-php8.4.27-20261024` after the 2026-11-04 rebase onto `2.6.15-php8.4.27-20261104` (`ef47bcb`).
Fixed directly, in the same commit as this rule. Check method: for every
`127\.0\.0\.1:30500/<name>:<tag>` in both files, require a tracked `*.yaml` containing that exact string *or* a
`tag: "<tag>"` HelmRelease value. Anything else is stale, unless the surrounding prose is explicitly historical.
Whoever rebases a fork (usually the upgrade specialist) should grep CLAUDE.md for the old tag in the same
commit. Re-checked 2026-12-15: `freshrss` and `wallabag` were stale again, both from the Monday patched-refresh
(`ceaba0d`), which rebuilds forks but never touches the docs. Fixed (`b036d65`), and the script fix is ticketed
(`c2ec456e`). Until that closes, expect this rule to catch every refreshed fork that CLAUDE.md quotes.

**Every CronJob's schedule must respect the nightly schedule (SCHEDULE.md).**
Check each `spec.schedule` against these, in Europe/London:
- If it runs **daily or less often**, it must not start or run in the **agent maintenance
  window, 22:00–02:00** (unattended upgrades roll out there), and must not start inside the
  **node maintenance window, 05:10–05:55**. An overnight batch job belongs in the **app jobs
  window, 02:00–05:00**, and must **finish** in it: it must set `activeDeadlineSeconds`, and
  schedule time + `activeDeadlineSeconds` must be at or before 05:00 (05:00–05:10 is buffer,
  not schedule time). A daytime job (06:00–22:00) needs its reason in a comment above
  `schedule:`. Jobs running hourly or more often and harmless to miss once are exempt.
- If it can restart or disrupt *any* workload or node (a rollout, restart, image bump, drain), it
  must not run in the **app jobs window, 02:00–05:00**. If it can disrupt `home-assistant` (HA,
  Predbat, ring-mqtt), `default/mosquitto`, `default/modpoll`, or the node they run on, it must
  not run in the **peak, 16:00–19:00** either.
- The same rules apply to every other overnight scheduler, checked wherever the audit can reach
  it: an app's own recurring jobs (Solid Queue `config/recurring.yml` in opsimath and
  mg-reporting), node-local cron/timers, the Mac's aswarm pipelines
  (`/Volumes/SSD/pipelines/*.yaml`, `type: cron` connections), and the rows of SCHEDULE.md's batch schedule (a third-party app's built-in jobs, e.g. Home Assistant's backups, are recorded there).
  Overnight (22:00–06:00), a daily-or-rarer job may only be an app job in 02:00–05:00, agent
  maintenance in 22:00–02:00, or a node reboot. The finish rule is the same: an aswarm cron
  pipeline's start + its agents' `timeout:` must be by 05:00; a scheduler with no hard limit
  (Solid Queue) needs start + twice its usual run time by 05:00, with the usual time recorded in
  SCHEDULE.md's batch schedule. And no daily job between 01:00 and 02:00 local,
  the hour clock changes skip (March) or repeat (October).
- It should set `spec.timeZone: Europe/London`. A schedule left on UTC moves an hour against
  these windows every BST: check its local time in **both** GMT and BST.
- Adding or moving a daily-or-rarer job means adding or updating its row in SCHEDULE.md's batch schedule.

Added 2026-11-26 (tm `6687a9cb`): the node reboot slots (then 04:15–05:00) sat inside the
battery's 02:00–05:00 cheap-charge window, rebooting Predbat's and HA's nodes mid-charge, and
nothing checked new schedules against anything else running overnight. Extended 2026-11-29 to
the agent maintenance window and the app jobs window, when agent upgrades moved to 22:00–01:00 and
the night was split so upgrades can't land mid-way through an app's batch.

Re-checked 2026-12-01 (first full Phase 1b): every live CronJob is in git, and every daily-or-rarer one is on
Europe/London and in its window. Every app scheduler, aswarm cron pipeline and node cron/timer fits its window.
SCHEDULE.md was stale on two rows, both fixed directly. mg-reporting's collectors moved into 02:00–03:55 that
morning (mg-reporting `e1b80a9`), and cve-scanner's run time was now measured. One violation was ticketed:
`cve-scanner` (Mon 07:00) has neither a hard limit nor a daytime reason above `schedule:` (`e319dcf9`). Check
method for the app side: read `production:` in each `~/projects/<app>/config/recurring.yml` and compare it with
the repo's last commit to that file. A change since the last audit is exactly what goes stale here.

Re-checked 2026-12-15: every live CronJob is in git, and all are in their windows. Three check-method notes:
- **A retired aswarm pipeline leaves a stale row.** `isfdb-weekly-monitor` was moved to
  `/Volumes/SSD/pipelines/bak/` on 2026-12-06 but kept its SCHEDULE.md row. Diff the table's aswarm rows
  against `ls /Volumes/SSD/pipelines/*.yaml`, not only the other way round.
- **App schedulers grow.** opsimath added `selling_nightly` (03:10) and `new_releases` (04:20). Their run
  times come from `solid_queue_jobs` in `app_production_queue` on `opsimath-db-0` (user `app`; finished
  rows are cleared hourly, so only the last night is there).
- **The Dependabot settings check needs an admin-scoped token.** With the fine-grained `GITHUB_TOKEN` in
  the env, `vulnerability-alerts` returns 403. Use the keyring login (`env -u GITHUB_TOKEN gh api ...`).
  Private repos (mg-reporting, home-assistant) report `security_and_analysis: null` even when security
  updates are on: read `repos/<owner>/<repo>/automated-security-fixes` instead. The weekly no-cache
  rebuild's cron may be in `ci.yml` (opsimath, mg-reporting), which starts `build.yml` via `workflow_run`.

**Every `image:` line has exactly one update owner (SECURITY.md, "Who updates what").** Check
every container and initContainer image in every manifest (HelmRelease `values` image overrides
too):
- `ghcr.io/ennui2342/*`: must carry a `# {"$imagepolicy": "flux-system:<name>"}` marker whose
  policy exists in `flux-system/*-image-automation.yaml`, **unless** the app is in SECURITY.md's
  "Exceptions" table. Flux owns it; it must not also match a `.github/dependabot.yml` directory
  without being ignored there.
- `127.0.0.1:30500/*`: must be a `patched_image` in `trivy/patched-images.yaml` (a fork: the
  reconcile scanner owns it), or one of our own local tooling builds (`k8s-toolbox`, `crane`,
  both with a Dockerfile in this repo), or in SECURITY.md's "Exceptions" table (`isfdb-mirror`).
- Anything else (a plain upstream tag): its directory should be listed in `.github/dependabot.yml`.
  Until tm `da4822f8` closes, report those not yet listed as a count, not as violations.
- A floating tag (`latest`, `latest-patched`, a bare branch name) has nothing to compare against,
  so no tool can own it: flag it (global CLAUDE.md, "Containerized release versioning").

Also check the other direction: every app in SECURITY.md's "Exceptions" table still has an open
tm task for its route forward, and no `CLAUDE.md` entry says "bump by hand" without being in
that table. Added 2026-11-29: the security-updates survey found `allsky-meteors` and
`isfdb-mirror` moving by hand with no recorded reason, Predbat's reason ("releases too often")
answered by pacing rather than a human gate, and nothing checking any of it.

**Every CronJob must set `activeDeadlineSeconds` and `concurrencyPolicy: Forbid`.** New rule 2027-01-01, for
sub-daily and daytime jobs too (the schedule rule above already required a deadline overnight). With `Forbid` and no
deadline, one hung run (a stuck NFS `stat`, an SSH session that never returns) blocks every later run, and nothing
fails: `KubeJobNotCompleted` only fires after 12 hours. Without `Forbid`, hung runs pile up instead. Found live: no
deadline on `cluster-health-monitor`, `linkding-task-sync`, `nas-raid-monitor` and `allsky-expire`, and no `Forbid` on
`nas-raid-monitor` and `syncthing-conflict-monitor`. The worst was `cluster-health-monitor`, the bridge that turns every
alert into a task. All fixed directly. Value: above the longest measured run with room to spare, and for a sub-daily
job below its interval where that leaves room. Measure it, don't guess:
`max_over_time((kube_job_status_completion_time{job_name=~"<name>-.*"} - on(namespace,job_name)
kube_job_status_start_time{job_name=~"<name>-.*"})[20d:30m])`. Also compare each existing limit with that number, since
run times grow: `syncthing-conflict-monitor` had reached 47 minutes of its 1h limit, now 1h30.

**Every CronJob must be covered by the "stopped running" alert, `CronJobNotSucceeding`.** Confirmed rule 2027-01-01 (tm
`540cb3a6`). `KubeJobFailed` only sees a failed Job, so a CronJob that is suspended or never scheduled went quiet, and so
did a `*/5` or `*/10` job failing every time (each failed Job is replaced before that rule's 15 minutes are up). Coverage
is automatic for hourly-or-more-often, daily and single-day weekly schedules; any other needs a pattern and limit in
`prometheus/alerting-rules.yaml`, with a test (RUNBOOK "CronJobs that stop running"). Check method: no
`CronJobScheduleNotWatched` alert firing, and the query `cronjob:success_age_limit:seconds` returns as many rows as
`kubectl get cronjob -A` (14 of 14 on 2027-01-01). Also check each limit still exceeds the interval plus an hour plus the
job's `activeDeadlineSeconds`.

**Nothing may assume a 90-day Let's Encrypt certificate.** New rule 2027-01-01 (Phase 2 pass). The default ACME
profile goes to 64-day certificates on 2027-02-10 and 45-day on 2028-02-16
(<https://letsencrypt.org/2025/12/02/from-90-to-45>). cert-manager's default renews with a third of the lifetime left,
so it adapts by itself, but a hardcoded `renewBefore` or an alert threshold of 21 days or more would misfire on a healthy
certificate (15 or more from 2028). Check method: `git grep -nE 'renewBefore|certificate_expiration'`, and `kubectl get
certificate -A -o json` for a `status.renewalTime` in the past. Compliant 2027-01-01: no `renewBefore` anywhere, both
certificates renew on time (`zephyr` 2027-01-17, `epigone` 2027-02-21). The expiry alert itself is still to come
(`d3cc0940`).

**Re-check log, 2027-01-01** (from here on, one dated entry for the whole run instead of a line in every rule). All rules
above were checked on the rendered Kustomizations, live objects and docs:
- **Known gaps, ticketed:** resources 15 containers / 14 workloads (`c6e594d0`; the `mdns` `setup` initContainer is off
  the list); probes 16 / 15 (`cb71bb32`, no change); orphaned PVCs, only the two `resiliosync-*` (`776f5af9`); app
  NetworkPolicies, none (`eba39725`).
- **Kubeconfig cert:** 67 days left, so it crosses the 60-day line on 2027-01-08. `9da1734f` raised to `!1`. Master's own
  copy runs to 2027-11-12, so only the Mac's file needs replacing. Cluster CAs still 2031-05-25.
- **k3s:** all nodes and both Plans on `v1.36.5+k3s1`, supported to 2027-06-28. Channels: `v1.36` is `v1.36.8+k3s1`,
  `stable` is `v1.37.4+k3s1` (`c2c2b99f`).
- **Docs tags:** every fork tag matches, but CLAUDE.md's Predbat tag was one Dependabot bump behind (v10.0.5, running
  v10.0.6). Fixed. The docs-tag rule covers plain upstream tags quoted in CLAUDE.md too, not only `127.0.0.1:30500/`.
- **Schedule:** two jobs added since the last audit had no SCHEDULE.md row (`project-audit`, mg-reporting's
  `check_briefing`). Fixed.
- **Update owners:** rsscast, new since the last audit, has Dependabot alerts and security updates off (`1a549f6a`).
  Check those two settings on every repo, not just that `dependabot.yml` exists.
- **Clean:** TTLs, affinity, ingress class, `Never`, floating tags, all 34 registry images, `patched-images.yaml`,
  exec-probe timeouts, unreachable manifests, deprecated APIs (only `endpoints` v1), `$imagepolicy` markers, docs
  coverage.
- **Open tasks whose premise has gone:** `ea78a8f2` and `0055ea17` asked for chart moves that had already happened, and
  were closed. Compare each open `Plan ... upgrade` task with the live chart or image version every run.

## Starter items — not yet verified repo-wide

(none at the moment)
