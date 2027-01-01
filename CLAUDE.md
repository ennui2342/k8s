# k8s Fleet Repository

This is the GitOps source of truth for the homelab Kubernetes cluster at `k8s.local`.
All active app manifests live here. Flux reconciles the cluster against this repo.

## Cluster Topology

- **k3s** v1.36.5+k3s1 (upgraded from the EOL v1.32.13 on 2026-10-24, one minor at a time). The version is declared in `k3s-upgrade/plans.yaml` and applied by system-upgrade-controller (`system-upgrade/`); to upgrade, bump both Plans and commit. See RUNBOOK's "Upgrading k3s" for the rules (one minor at a time, backup first, check the bundled Traefik chart, local-registry pull retries).
- **OS**: Ubuntu Server 26.04 LTS on all four nodes (rebuilt 2026-08-22, replacing the original Ubuntu 20.04 install that had gone EOL with no ESM attached — see RUNBOOK.md's "Phase 0" and git history around that date for the rebuild). cgroup v2 throughout, which matters: it's what previously blocked a k3s v1.36 upgrade attempt (hard-refused to start on the old cgroup v1 install) — the rebuild unblocked that upgrade, and it completed 2026-10-24 (see the k3s line above).
- **Master** (`k8s`, `ubuntu@k8s.local`, `192.168.0.8`): control plane only — tainted `node-role.kubernetes.io/control-plane:NoSchedule`. Directly accessible from dev Mac via SSH and kubeconfig. Single node, no HA (deliberate — see RUNBOOK.md's "Master Datastore Backup & Restore"); daily SQLite/kine datastore + TLS/cred backup to the NAS instead, node-local cron, not GitOps-managed. The 2026-08-22 rebuild included the first real end-to-end rehearsal of restoring this backup onto genuinely replacement hardware (not just a local integrity check) — worked cleanly first attempt; see RUNBOOK.md for what that surfaced (a k3s node-password gotcha when workers are also fresh hardware under the same procedure).
- **Workers**: `k8s-1` (`192.168.0.81`), `k8s-2` (`192.168.0.82`), `k8s-3` (`192.168.0.83`, added 2026-08-22) — all directly reachable from the dev Mac via SSH, same as master (flat network, see below; the old "workers reachable from master only" hop requirement no longer applies).
- **Physical network** (see RUNBOOK.md's "Physical & Network Topology" for the full history): flat `192.168.0.0/24` — master and all three workers connect as peers to the same switch, which uplinks straight to the home router. Replaced an earlier design where master routed the workers' traffic over its own Wi-Fi link (kept for the tower's portability); that link was retired once the NAS connection itself needed a wired path for reliability, at which point the portability the Wi-Fi design bought was moot anyway. From 2026-08-23 to 2026-09-06 the tower sat beside the desk with the switch's uplink to the NAS running over a powerline Ethernet adapter — the root cause of the recurring/jittery NAS ping latency behind the `NodeHighIOWait`/`NodeCriticalIOWait` alerts (tm task `50cad5c2`). **Resolved 2026-09-06:** tower moved back under the stairs onto the NAS's direct switch segment during the SD-card-work shutdown, powerline hop removed; post-move ping to the NAS is avg ~0.4ms / jitter <0.35ms from every node (was avg 25ms / jitter 19ms on `k8s-1`), and the Alertmanager IOWait silences were expired. See RUNBOOK.md for the full before/after.
- **Ingress**: Traefik v3 (bundled with k3s)
- **Storage**: NFS StorageClass `nfs-client` backed by `192.168.0.76:/mnt/md0/k8s` (all PVs are NFS — no local disk dependency)
- **VPN**: Tailscale Kubernetes operator (namespace: `tailscale`)
- **TLS**: cert-manager with Let's Encrypt (ClusterIssuer: `letsencrypt-prod`). Note: `*.k8s.ecafe.org` is internal DNS only — do not attempt TLS for those hostnames.
- **DNS for `*.k8s.ecafe.org` on Tailscale clients**: the Tailscale admin console has a Split DNS entry routing the `k8s.ecafe.org` domain (and all subdomains) straight to this cluster's CoreDNS (`10.43.0.10`, the `kube-dns` ClusterIP) rather than public DNS — Tailscale clients can reach that ClusterIP directly over the tailnet-routed service CIDR, avoiding the same home-router NAT-hairpin problem `webdav`'s Funnel ingress works around (see that entry above). CoreDNS answers with Traefik's own ClusterIP (`coredns/coredns-custom.yaml`, a `template` plugin override) rather than forwarding, so Tailscale clients hit Traefik directly without ever leaving the cluster network. Confirmed live 2026-08-23: the override's regex originally required a label before `k8s` (matching `grafana.k8s.ecafe.org` etc.) but not the bare apex `k8s.ecafe.org` itself, making the website completely unreachable for any Tailscale-connected client (while working fine on-LAN or off-Tailscale, and while the site/pod/ingress were all completely healthy the whole time) — fixed by widening the regex to make the leading label optional. Worth checking this override first for any future "site X.k8s.ecafe.org / k8s.ecafe.org isn't loading, but only for me" report before assuming an app-level problem.
- **GitOps**: Flux v2 pointing at `github.com/ennui2342/k8s` (branch: `main`)

## Scheduling Constraints

**These rules apply to every new workload added to this cluster.**

### Control plane is off-limits for user workloads
The master node (`k8s`) is tainted `node-role.kubernetes.io/control-plane:NoSchedule`. No user workload may run there. The k3s SQLite/kine datastore is sensitive to I/O and CPU latency — co-located workloads cause cascading failures (leader election loss, NodeNotReady events).

### All pod specs must include soft worker-preference affinity
Every Deployment, StatefulSet, and DaemonSet (user workloads) must include:

```yaml
affinity:
  nodeAffinity:
    preferredDuringSchedulingIgnoredDuringExecution:
      - weight: 100
        preference:
          matchExpressions:
            - key: node-role.kubernetes.io/control-plane
              operator: DoesNotExist
```

### DaemonSets that must run on all nodes
If a DaemonSet genuinely needs to run on the master (e.g. monitoring agents collecting control-plane metrics), it must explicitly tolerate the taint:

```yaml
tolerations:
  - key: node-role.kubernetes.io/control-plane
    operator: Exists
    effect: NoSchedule
```

### Nightly windows: see `SCHEDULE.md`
**All times Europe/London.** Overnight, only three things run: **agent maintenance 22:00–02:00**
(unattended upgrades; no app jobs), **app jobs 02:00–05:00** (every overnight batch job, whatever
schedules it; also the battery's cheap charge, so nothing is rolled out or restarted), and **node
reboots 05:10–05:55**. The **16:00–19:00 peak** protects the battery path (HA, Predbat, MQTT,
modpoll). A window is a finish line: a job's start plus its hard time limit must fit inside it.
Never schedule a daily job at 01:00–02:00 (clock changes). **`SCHEDULE.md` has the full rules and
the batch schedule** (every daily-or-rarer job, with time, limit, where it's defined and why it
runs then): read it before scheduling, moving or disrupting anything, and update it in the same
commit when you do.

## Cluster Hygiene Checklist

See `LINT.md` — the mechanically-checkable manifest standard for this repo, deliberately kept
out of this file so it can grow without adding context weight to every unrelated session.
**Check it before writing or editing any manifest**, the same way you'd run a linter before
committing. The periodic fleet audit and the nightly upgrade specialist both consult it
directly (and the audit extends it); this pointer is what makes sure an interactive session does
too.

## Security and patching

See `SECURITY.md`: how every layer gets security fixes (nodes, k3s, charts, our images, third-party
images, forks, off-cluster devices), the one-owner-per-update rule, deploy routes and their
exceptions, and the known gaps with their tasks. **Automatic by default**: a new app gets Dependabot
in its repo and Flux image automation here, and a manual step needs a written reason there.

## Actively Deployed Services

| Namespace | Service | Manifests | Notes |
|-----------|---------|-----------|-------|
| `allsky` | indi-allsky (all-sky camera receiver) | `allsky/` | Web/SyncAPI side of indi-allsky: the garden camera Pi (`indi-allsky.local`) uploads every image, panorama, timelapse, keogram and star trail here over SyncAPI. Deliberately **not** `indi-allsky/` — that path is a stale, gitignored March-2024 upstream source clone. `allsky-web` Deployment (1 replica, `Recreate`): gunicorn (`ghcr.io/ennui2342/indi-allsky-web:<tag>`, upstream's `docker/Dockerfile.gunicorn` at the same indi-allsky commit as the Pi plus `expire.sh`; source `ennui2342/indi-allsky-web`, CI-built, **no Flux image automation**, so bump the tag by hand, in step with the Pi) + an nginx sidecar (the patched `127.0.0.1:30500/nginx` image) that serves `/indi-allsky/images` straight from the images PVC and proxies the rest. `allsky-db` MariaDB 11.8 StatefulSet (local fork `127.0.0.1:30500/mariadb:11.8.10-patched-<date>`, gosu rebuilt on current Go, shared with isfdb-db; see `trivy/patched-images.yaml`). Static Retain PVs at `/mnt/md0/k8s/indi-allsky-{db,images,state}`: images is 150Gi RWX (≈75 GB steady state), state is the Flask-Migrate folder at `/var/lib/indi-allsky` (start_gunicorn.sh autogenerates and applies a revision on every start). gunicorn needs privilege escalation (its entrypoint `sudo chown`s). Nightly `allsky-expire` CronJob (12:00 Europe/London) runs `expire.sh` (images 30 d, videos 365 d), since a SyncAPI receiver never expires anything itself. `allsky.k8s.ecafe.org`, internal only on default web/websecure; the Pi uses `https://allsky.k8s.ecafe.org/indi-allsky` with cert verification off. **Public, read-only gallery at `https://zephyr.ecafe.org`** (tm `4ad5606d`): `allsky/public-ingressroute.yaml` is an IngressRoute on `publictls` only (router 443 → master:8445 → `kube-system/traefik-publictls-alt` → `publictls`) that allowlists GET/HEAD on the no-login views only, so login, SyncAPI, admin/config and every POST 404 there (re-check the allowlist when the image's upstream commit moves); cert `allsky/zephyr.ecafe.org-production` (HTTP-01, CoreDNS `zephyr.override` for the hairpin); http:// redirects to https. **zephyr.ecafe.org is a tabbed site** (tm `cf7463a1`, 2026-12-04): `/` 302s to `/allsky/`; **`/allsky/` is the landing page** (`allsky/zephyr-site/index.html`, a `configMapGenerator` ConfigMap mounted into the nginx sidecar; master copy in `~/projects/allsky/zephyr-site/`); **`/weather/` is the weather Pi's Zephyr WeeWX skin** (owned by `~/projects/weewx`), proxied by nginx to `http://192.168.0.220/weewx/zephyr/` behind a 60 s proxy cache that serves stale while the Pi is down; **`/_site/` is the shared CSS + tab bar** (`allsky/zephyr-shared/{zephyr.css,nav.js}`, master copy in this repo: a new tab is a line in `nav.js` + its nginx route + its allowlist entry). The weather Pi is weatherstation.local (standalone, not a node; a DHCP client, so the cluster depends on the router keeping it at .220). The All-sky page reads its weather card from `/weather/weather.json`; the old top-level `/weather.json` route (tm `c2ac591f`) was removed 2026-12-05 (tm `02db55f4`). **`/nestbox/` is the bird box tab** (owned by `~/projects/birdbox`), proxied by this nginx to `birdbox-web` in the `birdbox` namespace (resolved per request via cluster DNS, so a missing birdbox-web only breaks that tab); see the birdbox row. **`allsky-meteors` CronJob** (`*/10`, Forbid, tm `a2316080`, 2026-11-23): meteor scorer (`ghcr.io/ennui2342/allsky-meteors:<tag>`, public repo `ennui2342/allsky-meteors`, CI-built, Flux image automation `flux-system/allsky-meteors-image-automation.yaml` since 2026-11-29), read-only on the DB (app user) and the images PVC (fsGroup 10001), writes sqlite + JPEG crops to its own static Retain RWX PV `/mnt/md0/k8s/indi-allsky-meteors` (5Gi, kept off the images PV so `allsky-expire` never touches it); after every pass it also rewrites `public/` on that PV (`meteors.json` + `YYYY-MM-DD/*.jpg`, meteor class only), which the nginx sidecar mounts read-only (subPath `public`, never the sqlite) and serves at **`/allsky/meteors/`** (only `.json`/`.jpg`, everything else 404; on the public allowlist) for the All-sky page's Meteors card (tm `e9a1ad1b`, 2026-12-13); config `meteors.json` + `detect_mask.png` from `allsky/meteors-config/` (configMapGenerator; site location, so not in the public repo); daily outbound HTTPS to celestrak.org for TLEs. Added 2026-11-18 (tm `2ebdb42c`). |
| `birdbox` | birdbox-watcher | `birdbox/` | Always-on watcher for the Green Feathers GFIP3 nest box camera (`192.168.0.212`; source `ennui2342/birdbox`, public, `watcher/`; design and the season plan in that repo's `DESIGN.md`, master copy `~/projects/birdbox/`). Reads the camera's streams **from Frigate's go2rtc on the Mac Studio** (`rtsp://192.168.0.100:8554/birdbox{,_sub}`), never the camera directly (Frigate is the camera hub), so it depends on the Mac: a stream stalled 60 s exits non-zero (crash-loop alert + task; HA entities go unavailable via the MQTT last-will). Plain frame differencing per region (entrance hole / floor / walls, `birdbox/regions.json`), no ML (Frigate's stock detector scores real nest box birds near zero). Episodes (`entrance` visits, `inside`, `box` = lid/IR switch) to its own Postgres 18 (`birdbox-db`, static Retain PV), per-second series to InfluxDB database `birdbox` (infinite retention, created by the watcher), 1080p stills around each episode + every 5 min, a 360p frame a minute and continuous Opus audio to a 100Gi static Retain RWX PV kept **forever** (training data). MQTT `birdbox/#` + HA discovery: device "Bird box", entities `binary_sensor.bird_box_activity`, `sensor.bird_box_visits_today`, `sensor.bird_box_last_visit` (HA 2026.11 names them from the device, ignoring the published object_id). Measured ~0.4 cores / 220 MB on a Pi 4 (2026-11-29; request 500m, soft-avoids the Syncthing-loaded k8s-2). **Renderer + public tab (2026-12-05):** two CronJobs from the same image (`birdbox/render-cronjob.yaml`): `birdbox-render-live` every 15 min (today.json, latest still, season actogram data) and `birdbox-render-nightly` 02:10 (yesterday's portrait timelapse, nest frame, best clips fetched from Frigate's API on the Mac, construction film, the `#birdbox` digest). Output only to the data PV's `public/`, served read-only by `birdbox-web` (nginx, `birdbox/web.yaml`, page from the `birdbox-site` configMapGenerator, master copy `~/projects/birdbox/site/index.html`) and proxied by the allsky nginx as **https://zephyr.ecafe.org/nestbox/** (the Nest box tab). Never the raw archive or the stream. **Prompt `#birdbox` posts come from the watcher** (2026-12-14, `notify.py`): one message per bout of visits, posted ~15-30 s after the first and edited as the bout goes on (best frame, "went in"), plus milestone posts; the intent is to replace the Green Feathers app's own notifications. `BIRDBOX_MOUNT` = camera position version: bump on any rehang. Exactly 1 replica, `Recreate`. CI-built, Flux image automation (`flux-system/birdbox-image-automation.yaml`). Added 2026-11-29. |
| `cert-manager` | cert-manager | `cert-manager/` | Flux HelmRelease (v1.x.x); ClusterIssuer for ecafe.org |
| `default` | mosquitto | `mosquitto/` | MQTT broker, anonymous access, port 31883 (NodePort). Runs a local fork since 2026-12-15 (`127.0.0.1:30500/mosquitto:2.1.2-patched-20261221`, upstream `eclipse-mosquitto:2.1.2-alpine` plus `apk upgrade` for busybox/openssl CVEs, tm `ebfcd644`; see `trivy/patched-images.yaml`) |
| `default` | mdns-repeater | `mdns/` | Worker-only DaemonSet (master's own repeater removed 2026-08-22 during the flat-network migration — see git history — its sole job was bridging mDNS between master's two old physically-separate interfaces (private worker subnet + main LAN Wi-Fi), which no longer exist now that every node shares one flat switch; mDNS multicast works natively within a single broadcast domain, so nothing replaces it) repeating mDNS packets between the pod network (`cni0`) and the host's physical interface (`eth0`) so mDNS-discoverable devices stay visible to pods regardless of network topology; `hostNetwork: true`, `privileged: true`; image `127.0.0.1:30500/mdns-repeater:1.20261222.2345` (since 2026-12-06 compiled from upstream's own `mdns-repeater.c` on Alpine 3.25, because upstream's image is stuck on EOL Alpine 3.15 with no commits since 2020; the `setup` initContainer runs the same image, with iptables baked in, since 2026-12-22; recipe `trivy/patched-images/mdns-repeater/Dockerfile`, served from the local registry, `imagePullPolicy: IfNotPresent`) |
| `default` | modpoll | `solar/` | Reads FoxESS inverter via Modbus at 192.168.0.188, publishes to `solar/foxess` on MQTT |
| `default` | nfs-provisioner | `nfs/template.yaml` | NFS subdir external provisioner |
| `default` | syncthing | `syncthing/` | SyncThing file sync; config + data on NFS. Local fork again since 2026-12-22 (`127.0.0.1:30500/syncthing:2.2.0-ls241-patched-20261222`, tm `c38c2dc0`; plain upstream 2026-12-15 to 12-21): upstream `lscr.io/linuxserver/syncthing:v2.2.0-ls241` plus `apk upgrade` (busybox) and the syncthing v2.2.0 binary rebuilt with golang.org/x/net v0.64.0; see `trivy/patched-images.yaml` |
| `default` | webdav | `webdav/` | hacdias/webdav server for Zotero PDF attachment sync, running a local source rebuild of v6.0.0 on current Go (`127.0.0.1:30500/webdav:v6.0.0-patched-20261212`, see `trivy/patched-images.yaml`; upstream builds every tag on a stale Go). Moved from v5 2026-12-12 (tm `f7f96d25`): v6 runs as uid 1000, so a `chown-data` initContainer chowns the root-owned NFS data on each start; PROPFIND without `Depth` (or `infinity`) on a collection is 403 by design (Zotero sends 0/1), locks expire after 1 h, and unknown config keys stop the server; 20Gi NFS PV; `webdav.k8s.ecafe.org` ingress (internal/Tailscale, used by desktop Zotero) plus a Tailscale-operator Funnel Ingress (`webdav-funnel`) giving a trusted `*.ts.net` cert that works identically on-LAN and off — needed because Zotero for Android refuses self-signed/internal certs and the epigone.ecafe.org path hit home-router NAT-hairpin issues when accessed from inside the LAN; basic-auth user `zotero`, bcrypt password in `webdav-secret.yaml` |
| `default` | web | `website/` | nginx + PHP-FPM StatefulSet; serves k8s.ecafe.org. The landing page `index.html` lives in git (`website/site/index.html`, `website-index` configMapGenerator subPath-mounted over `/usr/share/nginx/html/index.html` in the nginx container, tm `5e7d2b5e`, 2026-11-25): edit it there, not on the volume. Everything else on the `web-data` NFS volume (`favicon.svg`, `/zephyr/`, ...) is still served from the volume |
| `epigone` | epigone routing | `epigone/` | Owns the `epigone.ecafe.org` cert-manager Certificate + Traefik IngressRoute for Home Assistant. Kept as its own namespace (decoupled from home-assistant) since it was briefly shared with webdav too; webdav now uses Tailscale Funnel instead (see below), so this currently only fronts Home Assistant, but stays separate in case another service needs the same public hostname later. |
| `freshrss` | freshrss | `freshrss/` | Self-hosted RSS reader, replacing Feedly — phase 1 of a Readwise Reader self-hosted evaluation (see `linkding`/`wallabag` below for the other phases). NFS-backed data + extensions PVCs; `rss.k8s.ecafe.org` ingress plus a Tailscale ingress for PWA/app installability testing. Custom `User-Agent` override (see recent commits) to fix bot-blocked feeds. Runs a locally-patched image (`127.0.0.1:30500/freshrss:1.31.0-patched-20261221`, see `trivy/patched-images.yaml`), upstream 1.31.0 plus a trixie-security dist-upgrade (zlib1g CVE-2026-85091). **Full text for chosen feeds** (2026-12-30, tm `58e36cd8`, for rsscast): the `install-extensions` initContainer runs `freshrss/extensions-install/install.php`, which installs the Af_Readability extension (pinned version + sha256) on the extensions PVC and switched it on once for user `ennui2342`, feeds 3/38/111/112 (Silicon Valley Product Group, Asking the Wrong Questions, Anthropic News, Anthropic Engineering Blog; news and analysis, replacing the first choice of three fiction magazines the same day, tm `ce31539d`). It never overwrites later changes, so change the feeds in FreshRSS's extension settings, not there. |
| `home-assistant` | homeassistant | `home-assistant/ha-*.yaml` | HA 2026.12 (local fork `127.0.0.1:30500/home-assistant:2026.12-patched-20261221-2`; HACS is now the built-in Marketplace), ClusterIP Service (not `hostNetwork` — corrected 2026-07-29, `ha-deployment.yaml` doesn't set it, only the `mdns-repeater` DaemonSet in this repo does), config on NFS; reachable at `home-assistant.k8s.ecafe.org` and, via `epigone/`, at `epigone.ecafe.org` |
| `home-assistant` | ring-mqtt | `ring-mqtt/` | Ring doorbell → MQTT bridge, RTSP port 30002. `config.json` is a `configMapGenerator` (`ring-mqtt/config.json`, no secrets) subPath-mounted read-only over `/data/config.json` — ring-mqtt in docker runmode has no env-var override for it. `mqtt_url` points at the **in-cluster broker Service** (`mqtt://mosquitto.default.svc.cluster.local:1883`), not the `k8s.ecafe.org:31883` NodePort: the CoreDNS override resolves `k8s.ecafe.org` to Traefik's ClusterIP for pods, which doesn't serve MQTT — that silently broke the Ring→HA doorbell-notification path from 2026-08-22 to 2026-09-09. The Ring OAuth token (`ring-state.json`) stays on the PVC, not in git. |
| `home-assistant` | predbat | `predbat/` | Predbat battery planner (springfall2008/batpred, plain upstream container `nipar44/predbat_addon:v10.0.6`, amd64+arm64; a local glibc fork 2026-12-15 to 2026-12-21 was retired, tm `3f2baf39`/`8b2d8fb0`). **The image tag is only the runtime** (OS, Python deps, `/addon/startup.py`): Predbat's own code runs from `/config` on the PV (`/config/predbat.py` `THIS_VERSION`; v10.0.0 since 2026-12-10) and moves only by Predbat's in-app updater (HA `update` entity; auto update off), never by a tag bump, so check the log's `currently running` line, not the tag, for the app version. **The tag moves by this repo's Dependabot** (`.github/dependabot.yml`, since 2026-11-29): Predbat ships several releases a week, so it gets one PR a week (Tuesday 11:00 UK), only releases at least 7 days old, patch/minor auto-merging on weekdays 10:00–15:00 UK, majors waiting for a human (SECURITY.md). Not Flux image automation, which can't pace or soak. Config of record is `predbat/apps.yaml` in `github.com/ennui2342/home-assistant` (`~/projects/home-assistant/`, the project formerly home-energy, renamed 2026-12-04); `predbat/apps.yaml` here is a copy (`configMapGenerator`, subPath-mounted read-only at `/config/apps.yaml`). Talks to the FoxESS inverter only through HA's API (`http://homeassistant-service.home-assistant.svc:8123`, its own HA long-lived token `predbat`). **In Control of the inverter since 2026-11-25 19:01** (`select.predbat_mode` = 'Control charge & discharge'; deployed in Monitor mode earlier that day, tm `9c862742`, cutover a manual, watched step with Mark per home-assistant `predbat/CUTOVER.md`). Never change `select.predbat_mode` or any `switch.predbat_*` from an automated session. A Deployment restart is safe (it resumes in the same mode within a minute), but avoid restarting in the 02:00-05:00 / 16:00-19:00 UK charge and peak-export windows. `apps.yaml` uses explicit Octoplus event entity ids, not regexes (a regex that can't match at startup is disabled until restart, batpred #6299). `Recreate`, 1 replica (never two Predbats). Working dir `/config` on a static Retain PV `/mnt/md0/k8s/predbat-config` (2Gi; the entrypoint copies its Python files in on first start). Web UI at `predbat.k8s.ecafe.org` (internal only, **HTTPS-only** on websecure with Traefik's default self-signed cert; plain HTTP on `web` only 302-redirects to https://, tm `3d46c670`) has a login since 2026-11-25 for its settings pages (`web_username: admin`, `web_password` in `predbat-secrets`; HTTP Basic auth, hence the redirect) and can change settings: never put it on `public`/`publictls`. Requests 512Mi, limit 2Gi |
| `isfdb` | isfdb-mirror | `isfdb/` | Self-hosted mirror of the Internet Speculative Fiction Database (ISFDB) — MariaDB StatefulSet (NFS PVC) seeded from ISFDB's weekly "5.5-compatible" MySQL backup, fronted by a small adapter service (`isfdb-adapter`, custom image `127.0.0.1:30500/isfdb-mirror:<tag>`, served from the local registry) exposing ISBN/title/series/author lookups as JSON at `isfdb-adapter.k8s.ecafe.org` (internal DNS only). A weekly CronJob (`isfdb-refresh`, Monday 02:00 UK time) lists ISFDB's public shared Backups Google Drive folder for the newest 5.5-compatible dump (no login; replaced the old ISFDB wiki scrape after the wiki started blocking `cloudscraper`, isfdb-adapter `307538f`), downloads it (`gdown`), and atomically swaps it into the live DB only after a row-count sanity check — a failed refresh leaves last week's data live. ISFDB's posting has gaps of a week or two and the Drive folder can move without notice (the refresh follows a move via ISFDB's backups blog page, isfdb-adapter PR 14), so a stale-dump failure is a watch item, not a fault: see RUNBOOK's ISFDB section before acting on one. As of 2026-08-19, the refresh job also posts run-start/complete/failure notifications to Discord (an incoming webhook to `#opsimath`, alongside opsimath's own posts, since 2026-12-07 (tm `1da413fc`); `#homelab` 2026-11-25 to 2026-12-06, opsimath's bot before that) — see the `isfdb-secret.yaml` entry below — giving visibility into *when* a run starts (before the ~20+ minute DB-load window), not just eventual success/failure. Originally built to back a self-hosted ISFDB metadata provider for `librarium/` (permanently removed from this cluster 2026-08-22 — see git history); still actively consumed by `opsimath/` (see that entry — reaches it via `isfdb-adapter.isfdb.svc.cluster.local:8080`), since ISFDB has no public API and Open Library/Google Books/Hardcover are too sparse for older or small-press SFF editions. **The adapter's source lives at `~/projects/isfdb-adapter/`** (public repo `ennui2342/isfdb-adapter`, its own reference implementation) — not in this repo. See `RUNBOOK.md`'s "ISFDB mirror" section for the clone/build/import rebuild steps. |
| `linkding` | linkding | `linkding/` | Self-hosted bookmark manager ("pinboard" — see the `pinboard` Claude Code skill), at `pinboard.k8s.ecafe.org` plus a Tailscale ingress for PWA installability. A CronJob (`linkding-task-sync`) polls linkding for bookmarks tagged `-task`, creates a corresponding `tm` task (`<cli.linkding-task-sync` provenance) for each, then strips the tag so the bookmark isn't re-processed — task lifecycle then belongs entirely to `tm`, no separate dedupe/auto-close bookkeeping in the sync job itself. |
| `mg-reporting` | mg-reporting | `mg-reporting/` | Competitor Watch for Chance & Counters (tm `ab70cca6`): a **worker-only** Rails 8.1 + Solid Queue app — no web server, no Service for the app, no Ingress — plus a dedicated Postgres 18 StatefulSet (`mg-reporting-db`, same shape and patched image as opsimath's, static Retain PV at `/mnt/md0/k8s/mg-reporting-db`). The worker's container sets `args: ["bin/jobs"]`, **not** `command:` — the image's `docker-entrypoint` runs `db:prepare` before `bin/jobs`, and `command:` would replace that ENTRYPOINT and skip it. **PRIVATE repo and PRIVATE image** (commercially sensitive, unlike Mark's other projects): `ghcr.io/ennui2342/mg-reporting` is pulled with a `ghcr-pull` imagePullSecret in-namespace, and Flux's `ImageRepository` authenticates with `flux-system/mg-reporting-ghcr` (both a read:packages-only PAT). CI-built, Flux image automation (`flux-system/mg-reporting-image-automation.yaml`, its own `ImageUpdateAutomation` scoped to `./mg-reporting`). The worker was first committed with `replicas: 0` so the production DB could be loaded from dev before the first scheduled collector run (06:20 Europe/London daily) — done 2026-11-11 (tm `05600a16`: `pg_dump` of dev's `app_development` only, restored as `app_production`, `ar_internal_metadata.environment` set to `production`), now `replicas: 1`. Keep it at exactly 1 (single Solid Queue supervisor, `Recreate` strategy). **App source lives at `~/projects/mg-reporting/`** (private repo `ennui2342/mg-reporting`). |
| `monitoring` | cve-scanner | `trivy/` | Weekly Trivy scan → dedupes/files/auto-closes `tm` tasks; see CVE Patch Management below. Also files a task when something in `trivy/release-watch.yaml` (installed from GitHub releases, not images: the FreshRSS extensions) has a newer release |
| `monitoring` | grafana | `prometheus/helmrelease.yaml` | grafana.k8s.ecafe.org, anonymous viewer access; managed by kube-prometheus-stack chart |
| `monitoring` | health-monitor | `health-monitor/` | CronJob, 30min: Flux Kustomization/HelmRelease failed-or-stalled checks (the only kubectl-based check left — CrashLoopBackOff/PVC/Node checks were removed 2026-07-27, now redundant with kube-prometheus-stack's default rules) **plus bridges every firing Alertmanager alert into a `<cli.cluster-health` `tm` task** (dedup/close on the alert's own fingerprint; a rule with a `tm_agent` annotation files to that app's agent instead, and only its owner closes that task, RUNBOOK "Rails background job alerts"; a task closes only after its alert has stayed gone for 2 consecutive runs, ~1 h, marked meanwhile by a `* ResolvedPending:` line, and one that re-fires within 24 h of closing is reopened, not re-filed, tm `72f4a770`) — see Monitoring & Alerting below |
| `monitoring` | home-energy-monitor | `home-energy/` | Daily CronJob (04:30 Europe/London, `Forbid`, TTL 604800) running `ghcr.io/ennui2342/home-energy:<tag>` (public image, stdlib Ruby, CI-built as `1.YYYYMMDD.RUN`; Flux image automation `flux-system/home-energy-image-automation.yaml`, its own `ImageUpdateAutomation` scoped to `./home-energy`). Added 2026-11-25 (tm `3f408bfa`). Daily: Octopus tariff/rate-change check, records the HA solar-forecast snapshots and yesterday's PV + peak import into InfluxDB `telegraf.energy_5y` (measurements `monitor_rates`, `forecast_daily`, `pv_daily`, `peak_daily`); on the 1st, a monthly model-vs-meter report (`monthly_report` + Discord). **Reads** InfluxDB `energy_5y.foxess_30m` (from `cq_foxess_30m`, RUNBOOK "InfluxDB retention policies"), HA REST at `http://homeassistant-service.home-assistant.svc:8123` (in-cluster Service DNS) and the Octopus API (outbound HTTPS); writes nothing to HA or the inverter. Posts to its own Discord webhook only on events/anomalies/failures (exits non-zero on failure, so `KubeJobFailed` → health-monitor task too). Pod sets `runAsUser: 10001` because the image's `USER app` is non-numeric and `runAsNonRoot` can't otherwise be verified. **App source lives at `~/projects/home-assistant/`** (repo `ennui2342/home-assistant`, renamed from home-energy 2026-12-04; the image, CronJob, dir and secret keep the home-energy name). |
| `monitoring` | influxdb | `monitoring/influxdb.yaml` | InfluxDB 1.8.0, 8Gi NFS PV |
| `monitoring` | kube-prometheus-stack | `prometheus/` | Flux HelmRelease (96.9.x since 2026-12-22, operator v0.96.0; 94.7.x from 2026-12-12, 94.6.x from 2026-12-09, was 70.10.x; `upgrade.crds: CreateReplace` so chart bumps refresh the operator CRDs); Prometheus + Alertmanager + Grafana + node-exporter + kube-state-metrics. node-exporter runs a local fork since 2026-12-22 (`127.0.0.1:30500/node-exporter:v1.13.1-distroless-patched-20261222`, upstream v1.13.1 rebuilt on Go 1.27.5 / x/net 0.64.0, tm `91b50a09`; `prometheus-node-exporter.image` in the HelmRelease, see `trivy/patched-images.yaml`), so a chart bump doesn't move its image. Alertmanager likewise since 2026-12-28 (`127.0.0.1:30500/alertmanager:v0.35.1-distroless-patched-20261228`, same kind of rebuild, tm `ae30af94`; `alertmanager.alertmanagerSpec.image`). Prometheus itself too, same day (`127.0.0.1:30500/prometheus:v3.17.0-distroless-patched-20261228`, tm `fba319be`; `prometheus.prometheusSpec.image`). Alertmanager → Discord routing exists (`prometheus/helmrelease.yaml`) but was silently broken from when it was first configured until 2026-07-27 (this Alertmanager version doesn't support `discord_configs`' `webhook_url_file`, so every operator reconcile failed — fixed via `HelmRelease.spec.valuesFrom` injecting the secret value directly instead). Discord messages use a compact custom template (`alertmanager.templateFiles` `discord.tmpl`: summary + description for one alert, one line per alert for several, capped at 10, no label/Source dumps), and `namespace="allsky"` alerts group per namespace so one camera Pi fault sends one message. kube-state-metrics' ServiceMonitor drops KSM's own `pod` and pins `instance` (`kube-state-metrics.prometheus.monitor.http.relabelings`, tm `a198764f`) so a KSM restart doesn't change every KSM alert's fingerprint and churn health-monitor's tasks |
| `monitoring` | nas-monitor | `nas-monitor/` | CronJob, 15min: SSH to the NAS, parse `/proc/mdstat`, Discord alert on RAID degradation; SSH key also reused by `pvc-usage-monitor` |
| `monitoring` | nas-diskio-monitor | `nas-diskio-monitor/` | CronJob, `*/5`: SSHes to the NAS as a dedicated low-privilege account (`k8s-monitor`, its own `nas-diskio-ssh-key` secret — *not* `nas-monitor`'s key or account), reads `/proc/diskstats` for `sdb`/`sdc`/`md0` and writes raw cumulative counters straight to InfluxDB line-protocol (`nas_diskio` measurement, `nas_30d` RP), bypassing telegraf. Added 2026-08-23 while investigating repeated `NodeHighIOWait` alerts (tm task `50cad5c2`) — this NAS's embedded net-snmp 5.4.4 doesn't compile in the UCD-DISKIO-MIB module, so there's no SNMP path for NAS disk I/O. `activeDeadlineSeconds: 120`, `backoffLimit: 2`, `ttlSecondsAfterFinished: 3600` (sub-daily, no RWO PVC — see LINT.md) |
| `monitoring` | os-eol-scanner | `os-eol-scanner/` | CronJob, weekly (Mon 02:15): reads each node's `status.nodeInfo.osImage` via the k8s API (no SSH needed) and flags Ubuntu LTS EOL approaching/passed — closes the gap the CVE scanner can't (trivy only scans container images, never the host OS) that let the whole fleet sit on an EOL, unpatched Ubuntu 20.04 for over a year unnoticed (tm task `b914610a`, resolved 2026-08-22 with a full node rebuild). No ESM assumed, since this fleet has never had it attached. Deliberately files tasks **untagged** (no `#~upgrade`/`#~deploy`/`#~health`) — an OS reimage is hardware-touching work like `b914610a` was, not something to auto-route to a specialist; `++ennui2342` for backlog visibility instead |
| `monitoring` | pvc-usage-monitor | `pvc-usage-monitor/` | CronJob, daily 02:40 UK (every 2h until 2026-12-11): real per-PVC usage vs. each PVC's own requested size, one `du` per bound PV directory over SSH to the NAS (reuses `nas-monitor`'s key), each with its own timeout; a directory it can't measure files a `PVCUsageUnmeasured` task instead of passing silently (the old single whole-export `du` timed out on every run from late Nov 2026 and exited 0, tm `f508e8d5`). Directories with private (0700, container-uid) subdirectories, mostly database datadirs (8 of them; the Postgres ones read only ~24K over SSH), are re-measured from the pod's own read-only NFS mount of `/mnt/md0/k8s` as root (the export is `no_root_squash`), since 2026-12-12 (tm `c270768a`); only if that fails too do they stay a logged lower bound. A full run measured 9m19s on 2026-12-11 — `kubelet_volume_stats_*` can't do this on this StorageClass, see that directory's script comment. Fires a `<cli.cluster-health` task at 90% of request; `nfs-subdir-external-provisioner` enforces no real quota, so this is a self-imposed budget check, not a hard limit |
| `registry` | registry | `registry/` | `registry:3.1.5` (was `registry:2` until 2026-12-09), NFS-backed PVC, NodePort 30500, plain HTTP + anonymous (LAN-only, never exposed beyond it). Target for locally-built images, replacing `docker save`/`scp`/`ctr images import` — see `RUNBOOK.md`'s "Local container registry" for the one-time per-node containerd trust config and Mac-side Docker Desktop config this needs (neither is GitOps-managed, both are node/workstation-local). Confirmed live 2026-07-29 (updated 2026-08-01 — `linkding` and `wallabag` forks added since): migration is complete — every custom/forked image in the repo (`mdns-repeater`, `isfdb-mirror`, `mosquitto`, `modpoll`, `home-assistant`, `telegraf`, `ring-mqtt`, `trivy`, `linkding`, `wallabag`, `syncthing`, the Flux controllers, `k8s-toolbox`) is now pulled from `127.0.0.1:30500` with `imagePullPolicy: IfNotPresent`; no manifest in the repo still uses `imagePullPolicy: Never` |
| `monitoring` | loki | `monitoring/loki.yaml` | Flux HelmRelease, chart `22.0.x` from the **grafana-community** repo (`https://grafana-community.github.io/helm-charts`), `deploymentMode: Monolithic`. Moved from grafana/loki 6.55.x on 2026-12-12 (tm `2815e4ad`): the OSS chart left grafana/helm-charts in March 2026, and grafana/loki 7.x is the Enterprise Logs chart, so don't "upgrade" back to it. Runs the chart's own Loki image (3.7.11 with chart 22.0.1; the 3.6.23 `loki.image.tag` pin was dropped 2026-12-13, tm `067e9cf6`), so the image moves with chart patches; log aggregation, 31-day retention, NFS storage. **Ruler enabled** (2026-11-20, tm `1f493a81`): rules come from git as ConfigMaps labelled `loki_rule` (the chart sidecar writes them to `/rules/fake`; e.g. `monitoring/loki-rules-allsky.yaml`, and `loki-rules-rails.yaml`: failed, killed or missed background jobs in **any** Rails + Solid Queue app, no per-app list, RUNBOOK "Rails background job alerts"), alerts go to the kube-prometheus-stack Alertmanager, so the same Discord route + health-monitor tm bridge as Prometheus alerts. The TSDB active index (`tsdb_shipper.active_index_directory`) is on a memory emptyDir, **not** the NFS PVC: on NFS, Loki deletes head-WAL files it still holds open, the client silly-renames them to `.nfsXXXX`, and the startup WAL cleanup fails fatally (`unlinkat ...: directory not empty`), so every restart crash-looped (hit live 2026-11-20). Don't move it back. The ingester WAL (`/var/loki/wal`) stays on the NFS PVC, so a restart can log a non-fatal `unable to cleanup stale tmp checkpoint ... unlinkat: directory not empty` (same silly-rename); it clears itself once the old pod's NFS handles are gone, and the 5-minute checkpoint cleanup then succeeds (seen 2026-12-21, gone by the next morning, tm `9b2f9a30`). Ignore it unless `checkpoint.*.tmp` dirs pile up in the WAL dir; keep the WAL on NFS, since an emptyDir WAL loses unflushed logs on every restart |
| `monitoring` | syslog-receiver | `monitoring/syslog-receiver.yaml` | LAN syslog → Loki (tm `1f493a81`): single-replica Grafana Alloy (chosen over EOL promtail, which `pod-logs` has since replaced too; local fork since 2026-12-22, `127.0.0.1:30500/alloy:v1.23.0-patched-20261222`: upstream v1.23.0 rebuilt on x/net 0.64.0 plus OS upgrades, tm `b07ee4ab`, see `trivy/patched-images.yaml`), RFC 5424 over TCP on **NodePort 30514** (any node IP; the all-sky camera Pi sends to `192.168.0.8:30514`). LAN-only: not forwarded by the router, not on Tailscale (the Connector advertises only pod/service CIDRs). Labels `job=syslog`, `host`, `facility`, `severity`, `app` (mapped from facility for the indi-allsky daemons: local6 → `indi-allsky`, local5 → `indiserver`, local7 → `indi-allsky-web`, local4 → `indi-allsky-upgrade`, kern → `kernel`, else APP-NAME). Feeds the `Allsky*` Loki alerts; see RUNBOOK's "All-sky camera log alerts" for testing and silencing |
| `monitoring` | pod-logs | `monitoring/pod-logs.yaml` | Ships pod logs to Loki: a Grafana Alloy DaemonSet (the same local `alloy` fork as syslog-receiver) on every node including master (control-plane toleration, for control-plane pod logs). Each pod tails only its own node's `/var/log/pods` (field selector on `spec.nodeName`), positions on a hostPath (`/var/lib/alloy-pod-logs`). Its relabel rules are a 1:1 port of the promtail chart 6.17.1 `kubernetes-pods` scrape config, so streams keep the same labels (`app`, `instance`, `component`, `node_name`, `namespace`, `job` = `<namespace>/<app>`, `pod`, `container`, `filename`, `stream`); keep them that way, since queries, dashboards and the Loki ruler rules match on them. Replaced promtail 2026-12-12 (tm `e1428177`): promtail is EOL and its last image carried 41 HIGH Go CVEs in the binary that no rebuild of ours could clear |
| `monitoring` | telegraf | `monitoring/telegraf.yaml` | Scrapes MQTT (mosquitto.default:1883), statsd, SNMP (NAS at 192.168.0.76). Runs a local fork since 2026-12-28 (`127.0.0.1:30500/telegraf:1.41.0-patched-20261228`, upstream 1.41.0 rebuilt with x/net 0.64.0 for CVE-2026-97044, tm `7e765362`; see `trivy/patched-images.yaml`); goes back to plain upstream once a release ships that x/net (1.41.1, due 2027-01-11) |
| `opsimath` | opsimath | `opsimath/` | Rails 8.1 / Ruby 4.0 app (tm ticket `748e2eac`) — web (Puma via Thruster) + a Solid Queue worker (no Redis/Sidekiq) + a dedicated Postgres 18 instance, all in-namespace. Syncs a Goodreads "to-read"-style feed and posts Discord notifications; reaches `isfdb-adapter` over in-cluster Service DNS (`isfdb-adapter.isfdb.svc.cluster.local:8080`) — deliberately not the public Traefik hostname, which resolves inconsistently depending on whether Tailscale's DNS resolver is in a given client's path. `opsimath.k8s.ecafe.org` ingress (HTTP-only — `router.entrypoints: web` annotation, since there's no TLS cert for this host; serving it on `websecure` with Traefik's self-signed default cert let a `Secure` `_app_session` cookie + a zone-wide `includeSubDomains` HSTS header get cached in browsers, which then broke plain-HTTP login with a permanent CSRF-422 redirect-to-login loop the app-side `force_ssl` carve-outs couldn't fix — 2026-09-02) plus a Tailscale ingress for the user's own remote access. Active Storage (cover images) PVC is `ReadWriteMany`, not this repo's usual `ReadWriteOnce` — web and worker are separate Deployments both needing concurrent write access, since Goodreads sync (which attaches covers) runs on the worker. Also runs `opsimath-cover-compare` (tm task `b54a5adc`), a stateless Python/FastAPI ORB+RANSAC image-similarity sidecar Deployment (no DB, no secrets, no persistent storage, ClusterIP-only, no Ingress) called by the worker over in-cluster Service DNS during Goodreads enrichment. **App source lives at `~/projects/opsimath/`, not in this repo** (public repo `ennui2342/opsimath`) — this repo only has the deployment manifests. Unlike isfdb-adapter/librarium's manual local-registry builds, opsimath is fully automated (`tm/`-style): its own CI pushes versioned tags to `ghcr.io/ennui2342/opsimath` and `ghcr.io/ennui2342/opsimath-cover-compare`, and Flux image automation (`flux-system/opsimath-image-automation.yaml`, a single `ImageUpdateAutomation` covering both images) redeploys automatically — see `RUNBOOK.md`'s "opsimath" section for the from-scratch-rebuild fallback only. |
| `rsscast` | rsscast-server | `rsscast/` | Picks long articles from FreshRSS and queues them as audio for Mark's phone (tm `f90efd2c`, 2026-12-31). Rails; source `ennui2342/rsscast` (public), `server/`, whose README has the settings, API and alert keys. The server holds the articles, queue and audio; a night worker on the Mac makes the audio and uploads it through the Tailscale ingress (up to 250 MB a request). One Deployment (`rsscast-server`, exactly 1 replica, `Recreate`): Puma also runs Solid Queue (`SOLID_QUEUE_IN_PUMA`), so there's **no worker Deployment**; the entrypoint runs `db:prepare`. Own Postgres 18 (`rsscast-db`, the shared patched image, databases `rsscast_production` and `_queue`) and 10Gi of packages at `/data`, both on static Retain PVs. Reads FreshRSS at `http://freshrss.freshrss.svc.cluster.local`, its only outgoing connection, and marks heard or skipped articles read there. **Tailscale only (`rsscast.tail611131.ts.net`), never public**: it serves other people's articles. Its `[Alert] <key>: <message>` log lines become the `RsscastAlert` Loki alert, one per key, with a task for rsscast's own agent (`monitoring/loki-rules-rsscast.yaml`). CI-built, Flux image automation (`flux-system/rsscast-image-automation.yaml`) |
| `system-upgrade` | system-upgrade-controller | `system-upgrade/` + `k3s-upgrade/` | rancher/system-upgrade-controller v0.20.2 (upstream manifests vendored in `system-upgrade/upstream/`, kustomize-patched to the repo's soft worker affinity, with no control-plane tolerations). Executes the `Plan`s in `k3s-upgrade/plans.yaml`, the cluster's declared k3s version, as privileged Jobs on each node. The `server-plan` Job is the one deliberate control-plane toleration in the repo (it has to run on master, since it upgrades it). Privileged + hostPath by design; no network policy (same as the rest of the cluster). Added 2026-10-24 for the 1.32 → 1.36 upgrade (tm 24344397). |
| `tailscale` | operator | `tailscale/` | Flux HelmRelease (1.x.x); `ts-k8s-connector` exposes the tm frontend; also runs the Funnel proxy for webdav (`ts-webdav-funnel` StatefulSet, auto-created from `webdav/funnel-ingress.yaml`) |
| `tm` | api + frontend | `tm/` | Task management app (`tm`; source `ennui2342/tm`, `~/projects/tm`). Renamed from `taskmgt` 2026-12-05 (tm `8aaca1ea`): namespace, images, static PV `tm-data-pv` → NAS `/mnt/md0/k8s/tm-data`, Tailscale host `tm`. In-cluster API: `http://api.tm.svc.cluster.local:8081`; see Flux image automation below |
| `wallabag` | wallabag | `wallabag/` | Self-hosted read-it-later app, replacing Instapaper — phase 1 of the Readwise Reader self-hosted evaluation alongside `freshrss`. NFS-backed data + images PVCs; `later.k8s.ecafe.org` ingress plus a Tailscale ingress for PWA installability testing. Runs a locally-patched image (`127.0.0.1:30500/wallabag:2.6.19-patched-20261221`, see `trivy/patched-images.yaml`, tm `2b66e615`): upstream 2.6.19 (Alpine 3.24 + PHP 8.3, newest stable) plus `apk upgrade` and symfony cache + http-client 5.4.57. The residual 7 CRITICAL + 21 HIGH are wallabag 2.6's vendored Symfony 4.4 line and twig 3.11 (twig >= 3.15 breaks Symfony 4.4's twig-bridge, so it can't be bumped alone), only fixed by wallabag 2.7 (tm `a9e71dfc`). An earlier php84 fork (2026-10-24 to 2026-11-25) was retired in tm `38a8a4ab`. |

### Off-cluster: Frigate NVR on the Mac Studio

Frigate is **not** on the cluster: it runs in Docker Desktop on the Mac Studio (compose project
`/Volumes/SSD/sync/projects/frigate/`, local-only git repo, UI `http://mac-studio.local:5001/`,
go2rtc RTSP restream on the Mac's `:8554`). Live since 2026-07-16. Its job is to filter Ring
doorbell motion down to people (without a Ring subscription the Ring app alerts on any movement). It depends on two cluster NodePorts
on master: ring-mqtt's RTSP restream (`192.168.0.8:30002`) and mosquitto (`192.168.0.8:31883`),
and HA consumes it through the `frigate` custom integration (in HA's `custom_components`). So
changing those NodePorts, or moving ring-mqtt/mosquitto, breaks Frigate and HA's driveway alerts.
**It is also the camera hub for `birdbox/`**: the watcher pulls the nest box streams from this
Frigate's go2rtc (`rtsp://192.168.0.100:8554/birdbox{,_sub}`), so the Mac being down crash-loops
`birdbox-watcher` (by design: no frames must never look like an empty box).

**Why not on the cluster** (reconstructed 2026-11-28, not recorded at the time; Mark recalls
"processing / ARM"): every node is a Raspberry Pi 4 (4 cores, 8 GB, arm64) with no detector
accelerator (no Coral, no GPU Frigate can use), and Frigate's object detection plus ffmpeg decode
is CPU-heavy (the config uses `detectors: cpu` with 4 threads). That load on Pi 4s would
compete with everything else and with the NFS-latency-sensitive workloads. Before proposing a move
to the cluster, solve the detector (e.g. a USB Coral on a worker) first.

### Key Ingress Hostnames
- `k8s.ecafe.org` — website
- `syncthing.k8s.ecafe.org` — SyncThing web UI, internal DNS only
- `home-assistant.k8s.ecafe.org` — Home Assistant (internal DNS only)
- `isfdb-adapter.k8s.ecafe.org` — ISFDB mirror adapter JSON API, internal DNS only
- `epigone.ecafe.org` — public hostname for Home Assistant (TLS via cert-manager, real Let's Encrypt cert), routed by `epigone/`'s IngressRoute
- `grafana.k8s.ecafe.org` — Grafana
- `allsky.k8s.ecafe.org` — indi-allsky all-sky camera gallery + SyncAPI receiver (internal DNS only; the camera Pi uploads to `/indi-allsky` over HTTPS with Traefik's default cert, verification off)
- `rss.k8s.ecafe.org` — FreshRSS (also on Tailscale, for PWA installability off-LAN)
- `pinboard.k8s.ecafe.org` — linkding bookmark manager (also on Tailscale as `pinboard.tail611131.ts.net`)
- `predbat.k8s.ecafe.org` — Predbat battery-planner web UI, internal DNS only, HTTPS-only (http:// redirects; Basic-auth login only: never expose publicly)
- `later.k8s.ecafe.org` — wallabag read-it-later (also on Tailscale, for PWA installability off-LAN)
- `opsimath.k8s.ecafe.org` — opsimath (also on Tailscale as `opsimath.tail611131.ts.net`), for the user's own remote access
- `rsscast.tail611131.ts.net` — rsscast server, Tailscale only (`rsscast/tailscale-ingress.yaml`; no `k8s.ecafe.org` name). Never expose publicly
- `tasks.k8s.ecafe.org` — tm frontend (also on Tailscale as `tm`)
- `webdav.k8s.ecafe.org` — WebDAV server, internal/Tailscale access (used by desktop Zotero)
- `webdav.tail611131.ts.net` — WebDAV server via Tailscale Funnel (`webdav/funnel-ingress.yaml`), trusted cert, works on-LAN and off (used by Zotero for Android); root URL, no path suffix. Required two one-time settings in the Tailscale admin console (not managed in this repo): "HTTPS Certificates" enabled (DNS tab) and the `funnel` node attribute granted to `tag:k8s` in the ACL policy
- `zephyr.ecafe.org` — PUBLIC read-only all-sky gallery (`allsky/public-ingressroute.yaml`, publictls via router 443 → master:8445, real Let's Encrypt cert). Still a CNAME to the `ennui2342.ddns.net` DDNS name; no longer served by `website/`

### Traefik Customization
The k3s-bundled Traefik is customized via `traefik/helmchartconfig.yaml` (a `HelmChartConfig`
targeting the `traefik` HelmChart k3s manages in `kube-system`) to set
`--providers.kubernetescrd.allowCrossNamespace=true`, required for the `epigone/` IngressRoute
to reference the `homeassistant-service` Service in the `home-assistant` namespace. Applying this restarts the Traefik pod
(brief downtime for all ingress hostnames).

It also raises `websecure`'s `readTimeout` to 600s (tm `c6a6df11`, 2026-12-17): Traefik's 60s default
covers the whole request body, and cut the all-sky Pi's slow video uploads. `web`, `public` and
`publictls` keep 60s, so a slow large upload must use HTTPS on the LAN/Tailscale side.

The same file defines the internet-facing entry points `public` (:8081) and `publictls` (:8444),
the only entry points the router forwards to (2026-10-24). `traefik/publictls-alt-service.yaml` exposes
`publictls` on a second port, :8445 (router 443, for zephyr.ecafe.org), since the router won't take two
rules to 8444; a separate Service so the HelmChartConfig, and Traefik, stay untouched. `web`/`websecure` are `asDefault`, so a route
is public only if it explicitly names `public`/`publictls`. See RUNBOOK's "Router port forwards".

## GitOps Principles

1. **Never `kubectl apply` without also updating the manifest here.** The repo is the source of truth.
2. **Never commit secrets in plaintext.** All secrets use SOPS+age encryption — see Secrets Management below.
3. **Record Helm release names, namespaces, and values** alongside chart installs (values files live next to templates).
4. **This directory must be sufficient to rebuild the cluster from scratch.** See `RUNBOOK.md`.
5. **Inactive or experimental manifests** are kept locally but `.gitignore`d until cleaned up.
6. **Keep `RUNBOOK.md` up to date** as the cluster evolves — update it whenever a new secret, bootstrap step, or post-rebuild check is added.
7. **Keep the project folder at `origin/main`, at the start and end of every k8s session or run.**
   `~/projects/k8s` is a clean copy that sessions start in, never a place to edit; work in a worktree.
   The launcher and the agent dispatcher deliberately don't update this folder (only a k8s session
   may change it), so it's on you: run `git -C ~/projects/k8s pull --ff-only` **first**, before
   investigating, and again **after pushing to `main`**. If the first pull changed `CLAUDE.md`,
   `LINT.md` or another doc you rely on, re-read it, since the copy you were started with is old.
   Flux's image automation commits here many times a day, so the folder falls behind even when no
   one has pushed. If it refuses, don't stash, reset or force: say what's in the way and leave it
   for Mark. (On 2026-12-31 it was 216 commits behind, tm `d8d320c4`.)
8. **Clean up finished worktrees at the end of every k8s session or run.** This is the repo's side of
   the global "Finish what you start" rule: the weekly `cleanup-sweep` (agents repo) skips k8s, so
   the k8s agent does it. Remove your own worktree and branch by hand once your work is on `main`,
   then, from `~/projects/k8s`, run `python3 worktree-cleanup/clean.py` (`--dry-run` to look
   first). It clears what others left, mainly the `bridge-cse_...` worktree the Remote Control host
   makes per session, which that session can't remove while it's running in it. It removes only
   worktrees that are in `origin/main`, clean, unlocked, with no Claude session in them and idle for
   a day, never by force, and prints why it kept the rest. Leave those unless they're yours.

## Secrets Management

**Current approach:** SOPS+age encryption. Secret files are named `*-secret.yaml`, encrypted
in-place before committing, and automatically decrypted by Flux's kustomize-controller at apply time.

**SOPS configuration:** `.sops.yaml` in the repo root targets `*-secret.yaml` files.
The age public key is embedded there. The **private key** lives only at
`/Volumes/SSD/sync/secure/k8s-flux-age.agekey` — never committed.

**Secrets managed in git (SOPS-encrypted):**
- `allsky/allsky-secret.yaml` — `allsky-secrets`: `MARIADB_ROOT_PASSWORD`/`MARIADB_PASSWORD`, `INDIALLSKY_FLASK_SECRET_KEY`, `INDIALLSKY_FLASK_PASSWORD_KEY` (a Fernet key that encrypts stored secrets such as API keys in the DB: **never change it** once set, or every stored API key becomes unreadable) and `INDIALLSKY_WEB_PASS`, the first web admin's (`ennui2342`) bootstrap password. All generated 2026-11-18. The SyncAPI user's API key is deliberately **not** stored here: it lives only in the DB (encrypted) and on the Pi
- `birdbox/birdbox-secret.yaml` — `birdbox-secrets`: `APP_DATABASE_PASSWORD` for the bundled Postgres (generated 2026-11-29) and `DISCORD_WEBHOOK`, the `#birdbox` incoming webhook the renderer posts with (from `~/projects/birdbox/.env`, added 2026-12-05 with `sops set --value-stdin`, never a plaintext copy)
- `flux-system/discord-webhook-secret.yaml` — Discord webhook for Flux notifications (`#homelab`; see Discord Notifications for all three `discord-webhook` copies)
- `syncthing/discord-webhook-secret.yaml` — Discord webhook for SyncThing conflict monitor
- `nas-monitor/discord-webhook-secret.yaml` — creates `discord-webhook` in the `monitoring` namespace; despite living in `nas-monitor/`, this is the shared secret `health-monitor`, `trivy`, and `pvc-usage-monitor` also read (each just references it by name, no separate copy) — don't assume it's NAS-specific or safe to remove if `nas-monitor` is ever decommissioned
- `nas-monitor/nas-ssh-key-secret.yaml` — SSH key for the NAS (port 9222), used by both `nas-monitor` (RAID monitoring) and `pvc-usage-monitor` (per-PVC `du`) — same multi-consumer caveat as above
- `nas-diskio-monitor/nas-ssh-key-secret.yaml` — creates `nas-diskio-ssh-key` in `monitoring`: a *separate* SSH key for a dedicated low-privilege NAS account (`k8s-monitor`, port 9222), used only by `nas-diskio-monitor` to read `/proc/diskstats`. Deliberately not the `nas-monitor`/`pvc-usage-monitor` shared key or its account — narrower blast radius for the metric-only diskstats read
- `webdav/webdav-secret.yaml` — hacdias/webdav config.yaml, contains bcrypt-hashed basic-auth password for the `zotero` user
- `tailscale/operator-oauth-secret.yaml` — Tailscale OAuth client ID + secret
- `prometheus/grafana-admin-secret.yaml` — Grafana admin username + password
- `isfdb/isfdb-secret.yaml` — MariaDB root password, plus `DISCORD_WEBHOOK` for `refresh.py`'s run-start/complete/failure notifications: since 2026-12-07 the same `#opsimath` incoming webhook as `DISCORD_WEBHOOK` in `opsimath/opsimath-secret.yaml` (the mirror exists for opsimath; update the two together, tm `1da413fc`). It was the `#homelab` webhook 2026-11-25 to 2026-12-06, and before that opsimath's bot token + a channel ID (switched because the job only posts, and a webhook can do nothing else)
- `freshrss/freshrss-secret.yaml` — `FRESHRSS_INSTALL`/`FRESHRSS_USER` bootstrap admin credentials
- `linkding/linkding-secret.yaml` — `LD_SUPERUSER_NAME`/`LD_SUPERUSER_PASSWORD`/`LD_SUPERUSER_EMAIL` bootstrap admin credentials
- `linkding/linkding-api-secret.yaml` — creates `linkding-api-token`, linkding's own API token, consumed by the `linkding-task-sync` CronJob
- `wallabag/wallabag-secret.yaml` — `SYMFONY__ENV__SECRET` app secret
- `home-energy/home-energy-secret.yaml` — `home-energy-secrets` in `monitoring`: `OCTOPUS_API_KEY`, `OCTOPUS_ACCOUNT`, `HA_ACCESS_TOKEN` (an HA long-lived token; the monitor only reads with it. Its master copy is `HA_ACCESS_TOKEN` in `~/projects/home-assistant/.env`. Since 2026-12-04 only the home-assistant project uses it for HA admin changes (dashboards, integration reloads): other projects, this one included, send HA work there (a PR to `ennui2342/home-assistant` or a tm task for `+cli.claude-code.home-assistant`). Never use `PREDBAT_HA_TOKEN` for that), `DISCORD_WEBHOOK` (the monitor's own webhook). Added 2026-11-25
- `predbat/predbat-secret.yaml` — `predbat-secrets` in `home-assistant`: one key, `secrets.yaml` (Predbat's `!secret` file: `ha_key: <HA long-lived token named 'predbat'>` and `web_password` for the web UI login, added 2026-11-25), mounted at `/secrets` with `PREDBAT_SECRETS_FILE=/secrets/secrets.yaml`. Added 2026-11-25
- `mg-reporting/mg-reporting-secret.yaml` — `mg-reporting-secrets`: `APP_DATABASE_PASSWORD` + `SECRET_KEY_BASE` (both generated), plus `GMAIL_USERNAME`/`GMAIL_APP_PASSWORD`/`DIGEST_TO`/`COMPANIES_HOUSE_KEY`/`DISCORD_FEED_WEBHOOK`/`INBOX_URL`/`INBOX_TOKEN` copied from `~/projects/mg-reporting/.env`. No `RAILS_MASTER_KEY` — the app takes everything from env. No model API keys either: `AI_GATEWAY_KEY`/`ANTHROPIC_API_KEY` were removed 2026-11-26 (tm `cfde5935`), since triage, venue profiles and the landscape analysis now run on the Mac, not the cluster. The worker's `checksum/secrets` annotation must be bumped on any change here (envFrom is read only at start)
- `mg-reporting/ghcr-pull-secret.yaml` + `flux-system/mg-reporting-ghcr-secret.yaml` — `docker-registry` pull secrets for the private `ghcr.io/ennui2342/mg-reporting` image (`ghcr-pull` for the pod, `mg-reporting-ghcr` for the Flux `ImageRepository`); username `ennui2342`, password the read:packages-only classic PAT `GHCR_READ_TOKEN` from `~/projects/mg-reporting/.env`. The first private-image pull secrets in this repo
- `trivy/ghcr-read-secret.yaml` — `ghcr-read` in `monitoring`: `username`/`password` for GHCR, the same read:packages-only `GHCR_READ_TOKEN` as mg-reporting's pull secrets, so the cve-scanner's `own-scan` pass can read the private mg-reporting image. Added 2026-11-29
- `opsimath/opsimath-secret.yaml` — `RAILS_MASTER_KEY` (decrypts `config/credentials.yml.enc`, which holds `secret_key_base` plus real Goodreads and Discord bot secrets — never baked into the image or committed anywhere, per the source repo's own `config/master.key`, itself gitignored there too) and `APP_DATABASE_PASSWORD` for the bundled Postgres, plus `DISCORD_WEBHOOK` (the `#opsimath` incoming webhook, from opsimath's gitignored `.env`; replaced the Rails-credentials bot token for notifications 2026-11-25) and `GOOGLE_BOOKS_API_KEY` (same `.env`, added 2026-12-31, tm `5a36a940`: turns on Google Books as a book source; without it the provider is simply off). Bump `checksum/secrets` on both the web and worker Deployments on any change here (envFrom is read only at start)
- `rsscast/rsscast-secret.yaml` — `rsscast-secrets`: `FRESHRSS_USER`, `FRESHRSS_API_PASSWORD` (FreshRSS's API password, not the login one), `WORKER_TOKEN` and `APP_TOKEN` (the Mac night worker's and the phone's API tokens), `SECRET_KEY_BASE`, `DATABASE_PASSWORD` (for the bundled Postgres). Master copy `~/projects/rsscast/.env`, whose `DISCORD_WEBHOOK` is CI's and `MAC_*` names a stand-in server's, so none of those is here. Bump the Deployment's `checksum/secrets` on any change; `DATABASE_PASSWORD` also has to be changed in Postgres (RUNBOOK's rsscast section). All but the FreshRSS pair replaced 2026-12-31 (tm `3bef85d1`). Added 2026-12-31

**Secrets NOT in git (provisioned imperatively or auto-managed):**
- `epigone/epigone.ecafe.org-production` — TLS cert (managed by cert-manager, auto-renewed)
- `flux-system/flux-system` — SSH deploy key for `github.com/ennui2342/k8s`; **write-capable** key
  named `flux-system-readwrite` (GitHub key ID: 145092103). The private key is stored only in the
  cluster secret and is not persisted anywhere. **On cluster rebuild:** generate a new SSH keypair,
  update the cluster secret, and add the public key as a write-capable deploy key on the GitHub repo
  (replacing the old key). The previous read-only key `flux-system-main-flux-system-./` (ID:
  145088789) was deleted — image automation requires write access to push tag updates.
- `flux-system/sops-age` — age private key for SOPS decryption; loaded from `/Volumes/SSD/sync/secure/k8s-flux-age.agekey` at bootstrap time

**Adding a new secret:** create a `*-secret.yaml` file next to the app manifests, add it to the
app's `kustomization.yaml` resources list, run `sops --encrypt --in-place <file>`, then commit.
See `RUNBOOK.md` for the full procedure.

## Flux Setup

Flux is bootstrapped pointing at `github.com/ennui2342/k8s`, branch `main`.
The Flux system manifests live in `flux-system/` (auto-generated by bootstrap, do not edit manually).

### Per-app Kustomizations

The root `kustomization.yaml` lists only `flux-system/` and `kustomizations/`. The bootstrap
`flux-system` Kustomization (`gotk-sync.yaml`, `path: ./`, `prune: true`) therefore reconciles
only the Flux system objects plus **one `Kustomization` CR per app directory** — `kustomizations/<app>.yaml`,
each `path: ./<app>`, `prune: true`, `wait: false`, its own `decryption` (SOPS), `interval: 1h`,
and a minimal `dependsOn` graph (infra: `nfs`/`cert-manager`/`traefik`/`coredns`/`tailscale`/`mdns`/`registry`;
`prometheus`+`monitoring` on `nfs`; apps with an NFS PVC on `nfs`; monitoring-namespace CronJobs on
`monitoring`; `epigone` on `cert-manager`+`traefik`). This gives failure isolation (a broken
`wallabag/` manifest no longer blocks `opsimath/`) and per-app deploy events
(`kustomization/opsimath …`, not `kustomization/flux-system …`).

**Adding an app:** create `<app>/` with its own `kustomization.yaml`, add `kustomizations/<app>.yaml`
(copy an existing one, set `path`/`name`/`dependsOn`), and add it to `kustomizations/kustomization.yaml`.
Do **not** add the app dir to the root `kustomization.yaml`.

**The `monitoring` and `home-assistant` namespaces are now in git** (`monitoring/namespace.yaml`,
`home-assistant/namespace.yaml`) — they were unmanaged (created by the original install) until the
per-app split, which needed them to exist for the dependsOn ordering to mean anything.

History: migrated 2026-09-06 (tm `9db56d2e`). The rollout was **not** clean — phase 2 combined the
root trim with flipping `flux-system` to `prune: false` in one commit, but that flip can't take
effect in the same reconcile that introduces it, so `flux-system` pruned ~25 pods / 6 namespaces
before flipping. Recovered (static `Retain` PVs saved most data; registry images re-pushed from the
Mac's Docker cache; isfdb-db reseeded; Prometheus/Loki history lost). **If this is ever redone
elsewhere: land `prune: false` in its own commit, let it reconcile, THEN trim the root.** See
RUNBOOK's "Per-app Kustomizations".

### tm Image Automation

Flux watches GHCR for new image tags and updates `tm/api.yaml` and `tm/frontend.yaml`
automatically on push to this repo.

- **ImageRepository**: watches `ghcr.io/ennui2342/tm-api` and `ghcr.io/ennui2342/tm-frontend`
- **ImagePolicy**: semver filter `1.x.x` (format: `1.YYYYMMDD.RUNNUMBER`)
- **ImageUpdateAutomation**: commits updated image tags back to this repo; Flux then reconciles

Manifests: `flux-system/tm-image-automation.yaml`

### Discord Notifications

**Channel: every homelab ops message goes to `#homelab`** (channel `1575241681689645086`), not
`#general` (moved 2026-11-25), through one route:
- **The `discord-webhook` secret** (identical copies in `flux-system`, `monitoring` and `default`,
  from `flux-system/`, `nas-monitor/` and `syncthing/`): the Flux relay, Alertmanager (`valuesFrom`),
  health-monitor, trivy, nas-monitor, pvc-usage-monitor, os-eol-scanner, the syncthing conflict
  monitor, master's backup script, and the Mac-side agent dispatcher and its agents (they read
  `monitoring/discord-webhook` at runtime). The URL's source is `DISCORD_HOMELAB_WEBHOOK` in this
  repo's gitignored `.env`. When it changes, update all three copies and bump the relay's
  `discord-webhook/changed` annotation (it reads the URL as an env var).

No bot tokens are left in the cluster: botkube, the last one (a Discord chat-ops bot for
kubectl/helm/flux commands, unused once alerts moved to Alertmanager), was removed 2026-12-11
(tm `d902aaf8`).

Prefer an incoming webhook for anything that only posts: a webhook URL can only post to its one
channel, while a bot token can act anywhere the bot can.

Not homelab ops, so deliberately elsewhere: opsimath's own app notifications (`#opsimath`, the
`DISCORD_WEBHOOK` in `opsimath-secrets`), isfdb-refresh (`#opsimath` too, since 2026-12-07: a copy of
that same webhook in `isfdb/isfdb-secret.yaml`, so update both when it changes), home-energy (`#home`), mg-reporting (`#mg-reports`).

**CI build notifications are app messages, not ops:** each app repo's GitHub `DISCORD_WEBHOOK`
secret is the app's own webhook (its `.env` `DISCORD_WEBHOOK`: allsky → `#allsky`, home-energy →
`#home`, opsimath → `#opsimath`, birdbox → `#birdbox`), so "✅ <app> deployed" lands in the app's
channel. Only Flux's apply/failure events (the relay) go to `#homelab`. So a deploy shows up twice,
by design: the build in the app's channel, the apply in `#homelab`. (birdbox was first wired to
`#homelab` by mistake, 2026-11-29; corrected the same day.)

Flux alerts on deployment events via Discord webhook. Manifests: `flux-system/discord-alert.yaml`.
The Provider is `type: generic`, pointing at `flux-system/discord-relay/` (`flux-discord-relay`,
a stdlib-Python Deployment on `k8s-toolbox`, script in a `configMapGenerator` ConfigMap), not Flux's
own `discord` type, which can't be templated and attaches every event's metadata (revision, token
sha256, app-version) as embed fields. The relay batches events for 20s and posts one compact embed,
one line per event (`✅ **opsimath** · Deployment/opsimath-web configured · 4129a52`), failures first.
If the relay is down, Flux notifications are dropped (the pod is covered by the usual Prometheus alerts).
The `Alert`'s `exclusionList` suppresses non-actionable chatter — HelmRepository index polling,
the GitRepository per-commit "stored artifact for commit" line, the per-Kustomization
"Reconciliation finished in Xs" heartbeat (fires on every reconcile; with 33 per-app
Kustomizations that's ~30 no-op heartbeats per push, enough to make Discord rate-limit), and
transient "Dependencies do not meet ready condition". What still comes through: a real change
(`<obj> configured`, now per-app named) and any failure (different message text, unaffected by
the exclusions). A genuinely stalled Kustomization is `health-monitor`'s job (Flux
failed-or-stalled check → `tm` task), not a Discord page.

## Monitoring & Alerting

**Principle: an alert that needs action must produce a tracked task, not just a Discord message.**
A Discord ping alone is easy to miss or forget — it competes with every other channel message,
has no owner, no priority, and nothing re-surfaces it. Confirmed live 2026-07-27: Alertmanager's
Discord delivery had been silently broken since it was first configured (this Alertmanager
version doesn't support `discord_configs`' `webhook_url_file` — every operator reconcile failed),
and separately, once fixed, a correctly-firing `KubeJobFailed` alert had already been sitting
unactioned for 24+ hours because nothing turned "alert fires" into "someone/something is on the
hook to look at it." Every alerting mechanism in this cluster should end in a `tm` task (usually
via the `<cli.cluster-health` or `<cli.cve-scanner`/`<cli.reconcile-scanner` source tags, which
are worked by the k8s agent through the agent dispatcher — see CVE Patch Management below), with Discord as a
secondary, immediate-visibility notification alongside it, not a replacement for it. This applies
symmetrically to closing: a task that auto-closes should also post to Discord, not just go quiet.
**Corollary: keep Alertmanager's `repeat_interval` long (default: 24h), not short.** Once a
`tm` task exists for an alert, that task — not Discord — is the durable, ongoing tracker; a
short `repeat_interval` (the Alertmanager default is much shorter) just re-spams Discord with
the same already-tracked, unchanged failure while nothing new is happening. Confirmed live
2026-08-27: a weekly `isfdb-refresh` CronJob failure sat for 4 days re-notifying every 4h (~24
pings) for one already-filed task, before the next scheduled run could even retry it. Don't
drop `repeat_interval` to zero/disable it entirely, though — some periodic re-notification is
still worth keeping as an independent safety net in case the task-bridge itself silently breaks
(see the `health-monitor` blind-spot corollary below, `tm` task `54e03d81`) — 24h is long enough
to kill the spam while still catching that failure mode within a day. This is the default for
*all* alerts routed through Alertmanager (`prometheus/helmrelease.yaml`'s `route.repeat_interval`),
not something to tune per-alert or per-CronJob.
**Corollary, confirmed live 2026-08-24/25: a bridge that can't reach its own data source must fail
loud, never silently report "all clear."** `health-monitor` went blind to Alertmanager for at least
the tail end of a 2-day `k8s-1` `NodeNotReady` outage (root cause: a hostname collision with `k8s-2`
baked into `k8s-1`'s cloud-init seed during the 2026-08-22 reimage — see `tm` task `54e03d81`), and
reported "no issues" every 30 minutes instead — even though `KubeNodeNotReady`/
`KubeStatefulSetReplicasMismatch` were firing continuously the whole time and would otherwise have
caught it on the first run. It now files its own `!1` task when the Alertmanager fetch fails, and —
found only by live-testing that fix, not by reading the code — a matching bug where "no data" was
misread as "nothing firing," silently auto-closing genuinely still-firing alert tasks during the
same outage window. Both are fixed (`health-monitor/health-monitor.yaml`). Any future
Alertmanager-bridging or similar polling script should apply the same rule: an unreachable data
source is itself an alertable condition, and must never be allowed to look identical to "checked,
found nothing."

`kube-prometheus-stack`'s default `PrometheusRule`s (Alertmanager, routed to Discord via
`prometheus/helmrelease.yaml`) already cover most general cluster-health failure modes
(CrashLoopBackOff, NotReady nodes, PVC errors, stuck Jobs, container-waiting-reason problems like
`ImagePullBackOff`/`ErrImageNeverPull` — this last one is what let a stuck `cve-scanner` pod run
for over an hour undetected before this repo had anything watching for it) — prefer relying on
and, if needed, tuning these over writing new bespoke Python detection scripts. `health-monitor/`
bridges every firing Alertmanager alert into a `tm` task this way; only write a new custom
`PrometheusRule` (`prometheus/alerting-rules.yaml`) or a genuinely custom script when the data
Prometheus already collects can't answer the question — e.g. `pvc-usage-monitor/` exists because
`kubelet_volume_stats_*` cannot give real per-PVC usage on this NFS StorageClass (confirmed live:
every PVC reports identical values, since kubelet does a cheap `statfs()` on the shared mount, not
a real per-directory walk — this is also why `prometheus/alerting-rules.yaml`'s
`PersistentVolumeFillingUp` is a single cluster-wide alert rather than per-PVC).

**A CronJob that stops running alerts too** (`CronJobNotSucceeding`, 2027-01-01, tm `540cb3a6`): every CronJob
is covered from its creation, with a limit taken from its schedule. A schedule that isn't hourly-or-more-often,
daily or weekly raises `CronJobScheduleNotWatched` until it's given a limit. RUNBOOK "CronJobs that stop running".

**Principle: lightweight/periodic CronJobs should use `k8s-toolbox/` (or another pre-built,
`imagePullPolicy: IfNotPresent` image pulled from the local registry), never `apk add`/`apk
update && apk upgrade` at runtime.**
Confirmed live 2026-07-27: a "flapping NodeHighIOWait" alert on k8s-2 (a Pi-class node whose entire
root filesystem is one already-79%-full eMMC/SD card) turned out to have nothing to do with the NFS
server — its physical disk stayed under 6% utilization throughout, including during a confirmed
35% CPU-iowait spike on k8s-2 at the same instant. The real cause was several CronJobs
(`nas-raid-monitor`, `cluster-health-monitor`, `linkding-task-sync`, ...) each reinstalling Alpine
packages from scratch on every single invocation — real local disk writes, every 15-30 minutes, on
whatever node the scheduler picked, compounding whenever multiple jobs landed on the same node
together (as they did at the exact spike moment). `health-monitor`'s original "live-upgrade"
pattern (apk update/upgrade every run, to dodge a static image going stale on CVEs) predates the
reconcile-scanner mechanism above and made sense before it existed — it no longer does, since a
static image now gets caught and flagged like any other image if it accumulates CVEs. Use
`127.0.0.1:30500/k8s-toolbox:1.36.8-20261228` (source: `k8s-toolbox/Dockerfile` — `alpine/k8s`
base (a newer patch of the k3s minor is fine; kubectl itself is compiled in the Dockerfile from the matching upstream tag on patched Go, since 2026-12-28, tm `70b99875`, because every published kubectl was built on Go 1.26.11: bump `KUBECTL_VERSION`/`KUBECTL_COMMIT` with the base, and drop that stage once upstream's build scans clean), `apk update && apk upgrade` for current OS packages, plus `openssh-client curl jq python3
py3-yaml`, with alpine/k8s's unused helm/aws/eksctl/kustomize/krew/pip toolchain stripped, since that carried almost all its CVEs) for any new lightweight CronJob needing these tools; extend that Dockerfile rather than
reaching for `apk add` in a `command:` block. Rebuild + repush with a new date-suffixed tag (same
`kubectl-version-YYYYMMDD` pattern) whenever the weekly CVE scan flags this image or the k3s
version bumps.

## CVE Patch Management

**The overall policy and map is `SECURITY.md`**: who updates what (app-repo Dependabot, Flux image
automation, this repo's Dependabot, the reconcile scanner), deploy routes and their exceptions, what
the scanner files, and what isn't covered (off-cluster devices). Read it before changing how
anything is updated or deployed. What follows is the mechanics.

Weekly Trivy scan (`monitoring/cve-scanner` CronJob, Monday 03:30 UK time, 1h limit, `trivy/trivy.yaml`) files one
`tm` task per vulnerable image (OS and library CVEs; our own and forked images are scanned in a
second `own-scan` pass, since `trivy kubernetes` can't reach the local registry or our arm64-only
images, and an image no pass can read files a `CVE scanner could not scan` task) (`+cli.claude-code.k8s <cli.cve-scanner`), deduping on creation and
auto-closing tasks for images no longer flagged. Images with the identical fixable CVE set and the
same fix route (local forks/builds, our ghcr app images, or third-party images in the same
namespace, i.e. one chart) share one `Shared CVE set in N images` task instead (tm `b2df07a3`,
2026-12-15: the 12-14 scan's 25-task cap was mostly a few base-image CVE sets filed once per image);
patched-refresh claims and settles those like a fork's own task. A fork's CVEs that no rebuild can fix (vendored
app deps, upstream Go binaries) are listed as `accepted_residual` on its `trivy/patched-images.yaml`
entry, with the open task tracking the real fix, and aren't filed until that task closes (SECURITY.md,
"A fork's lifecycle"). k3s-bundled `rancher/*` images (Traefik,
local-path-provisioner, klipper-lb/helm) are the exception: no standalone bump exists, so instead
of one task each they're folded into the single `#~k3s-upgrade` task (existing human one reused,
§wait preserved; only its `CVE scan`/`BundledCVEHash` lines are rewritten, and only when that
CVE set changes) — they used to be re-filed every Monday and closed as duplicates, burning
nightly upgrade slots (2026-09-21/28). The k8s agent works the queue: since 2026-12-11 it is
started by the **agent dispatcher** (`~/projects/agents/dispatcher/live.py`, aswarm pipeline
`agent-dispatcher`, every 30 min; it replaced the tag-routed `agent-orchestrator`), like every
project agent: anything assigned to `cli.claude-code.k8s` is the agent's to do. It reads the task
and follows the matching procedure: deploy, upgrade or health (`~/projects/agents/k8s/*-prompt.md`,
the former specialist prompts, in the private `ennui2342/agents` repo, not this one). The
dispatcher runs **one k8s agent at a time**, in a detached worker (`runs/k8s.lock`), starting
upgrade/health work only 22:00–01:10 and deploy work only 06:00–19:00 (the `#~upgrade`/`#~health`/
`#~deploy` tags are kept as that timing hint; `SCHEDULE.md`), up to 15 runs a day. The full record
of each run goes onto its task; Discord gets one line per task.

Trivy's scan is container-image-only — it never sees the host OS itself, which is why the
whole fleet sat on an EOL, unpatched Ubuntu 20.04 for over a year with nothing catching it
(tm task `b914610a`, resolved 2026-08-22 via a full node rebuild). `monitoring/os-eol-scanner`
closes that specific gap (weekly, checks each node's Ubuntu version against known LTS EOL
dates) using the same file-a-task/dedupe/auto-close shape as the CVE scanner, but files tasks
**untagged** rather than routing them to the upgrade specialist — an OS reimage is real
hardware-touching work, not something to hand to an unattended agent the way an image rebuild
is.

Routine host-OS security patches themselves are handled by `unattended-upgrades`, present by
default on the base image, not something this repo configures — except the actual **reboot**
to activate a patch that needs one (kernel updates, mainly), which is: see
`node-provisioning/` (`52unattended-upgrades-local.conf` + `k8s-gated-reboot.{sh,service,timer}`),
deployed by hand to every node (not GitOps-managed, host-local like the containerd registry
trust config and master's backup cron). unattended-upgrades' own `Automatic-Reboot` is off;
`k8s-gated-reboot.timer` reboots at the node's slot **only if Prometheus shows the cluster
healthy** (all nodes Ready, nothing crash-looping, no Running pod stuck not-Ready, and
kube-state-metrics actually reporting), otherwise holds and posts a `NodeRebootHeld` alert that
health-monitor turns into a task. Added after 2026-11-12, when the old blind timer rebooted all
four nodes onto a kernel (7.0.0-1023) that broke container AppArmor, k8s-1 first and the rest
anyway (tm 17f100eb). **Reboots happen only in the nightly maintenance window, 05:10–05:55, staggered per node (master
05:10, `k8s-1` 05:20, `k8s-2` 05:30, `k8s-3` 05:40), if one's pending** — see `SCHEDULE.md`
for the window and what must stay out of it. (Was 04:15–05:00 until
2026-11-26; moved out of the battery's 02:00–05:00 charge window, tm `6687a9cb`.) Staggered
deliberately, not a single shared time: every node runs the identical OS image, so an update
needing a reboot tends to land on all four within the same day or two, and a shared time would
mean the whole cluster going down simultaneously with no cross-node awareness — a smaller-scale
echo of the exact problem this fleet's 2026-08-19/22 rebuild was about. Master first so it's
stable before any worker needs to rejoin it; each node's gate holds if the previous one didn't
come back healthy.

Images with no upstream fix get rebuilt locally and forked (`127.0.0.1:30500/*-patched`,
`imagePullPolicy: IfNotPresent`, pushed to the local registry). Every fork
is tracked in `trivy/patched-images.yaml` alongside a reproducible Dockerfile under
`trivy/patched-images/<name>/`. Routine rebuilds are mechanical: the Monday 21:50 `patched-refresh`
aswarm pipeline (`trivy/patched-images/refresh.py`) rebuilds every fork against a fresh base and
deploys the ones that scan cleaner, so specialists only get what a rebuild can't fix (RUNBOOK
"Weekly refresh"). The same scan also re-checks each fork's plain upstream image
weekly and files a `<cli.reconcile-scanner` task to revert once upstream ships an equivalent fix —
see `RUNBOOK.md`'s "CVE Patch Management" section for the full mechanics.

## Directory Structure Notes

```
.github/          — dependabot.yml (third-party image tags, Predbat first) + dependabot-automerge.yml (patch/minor, weekdays 10:00–15:00 UK); see SECURITY.md
kustomizations/   — one Flux Kustomization CR per app dir (path ./<app>, own SOPS decryption, dependsOn) — see Flux Setup > Per-app Kustomizations; root kustomization.yaml lists ONLY flux-system/ + kustomizations/
allsky/           — indi-allsky web/SyncAPI receiver for the garden all-sky camera: gunicorn + nginx-sidecar Deployment, MariaDB StatefulSet, static Retain PVs (db/images/state/meteors), nightly expire CronJob, allsky-meteors scorer CronJob (+ meteors-config/), zephyr-site/ (All-sky tab) + zephyr-shared/ (/_site/ shared CSS/tab bar, master copy), internal ingress, public read-only zephyr.ecafe.org IngressRoute + Certificate (not `indi-allsky/`, which is a gitignored stale upstream clone)
birdbox/          — Nest box watcher (namespace birdbox): watcher Deployment (Recreate, reads Frigate's go2rtc on the Mac), renderer CronJobs (live */15, nightly 02:10), birdbox-web (nginx, serves the Nest box tab: site/index.html configMapGenerator + the data PV's public/ read-only), Postgres 18 StatefulSet + static Retain PV, 100Gi static Retain RWX data PV (forever), regions.json configMapGenerator, secret (DB password, #birdbox webhook); image via Flux image automation
cert-manager/     — Flux HelmRelease + HelmRepository (jetstack) + ClusterIssuer
coredns/          — CoreDNS override resolving k8s.ecafe.org (apex + subdomains) straight to Traefik's ClusterIP, for Tailscale Split DNS clients — see Cluster Topology's DNS note above
flux-system/      — Flux bootstrap output + SOPS patch + alert config + discord-relay/ (compact Flux→Discord formatter)
dashboards/       — Custom Grafana dashboard ConfigMaps (Solar, Observatory, NAS Monitor, Weather Station)
epigone/          — epigone.ecafe.org namespace: cert-manager Certificate + IngressRoute fronting Home Assistant
freshrss/         — Self-hosted RSS reader (Readwise Reader evaluation, phase 1): deployment, data/extensions PVCs, internal + Tailscale ingress, bootstrap secret, extensions-install/ (initContainer script: pinned Af_Readability extension)
health-monitor/   — CronJob: Flux Kustomization/HelmRelease checks + Alertmanager→tm bridge (see Monitoring & Alerting)
home-assistant/   — HA deployment, service, ingress, PVC
home-energy/      — Daily home-energy-monitor CronJob (monitoring ns; Octopus tariff check + HA forecast/PV/peak records into InfluxDB energy_5y, monthly model-vs-meter report), secret; image via Flux image automation
isfdb/            — Self-hosted ISFDB mirror: MariaDB StatefulSet, adapter Deployment (JSON API over the mirror), weekly refresh CronJob; adapter/ holds the custom image source (Dockerfile, adapter.py, refresh.py)
master-backup/    — k3s-backup.sh, deployed by hand to master (node-local cron, not GitOps-managed) — see RUNBOOK "Master Datastore Backup & Restore"
node-provisioning/ — Host-local config deployed by hand to every node (not GitOps-managed): 52unattended-upgrades-local.conf, 99-k8s-apparmor.conf (sysctl; kernel 1023 AppArmor stacking broke in-container signals 2026-11-12, see RUNBOOK 0f-bis)
k8s-toolbox/      — Dockerfile only, no manifests: shared image for lightweight CronJobs (kubectl + openssh-client/curl/jq/python3/py3-yaml), see Monitoring & Alerting
linkding/         — Self-hosted bookmark manager: deployment, data PVC, internal + Tailscale ingress, bootstrap + API-token secrets, linkding-task-sync CronJob (bookmark→tm bridge)
mg-reporting/     — Worker-only Rails app (private GHCR image): Solid Queue worker Deployment (replicas: 1), bundled Postgres 18 StatefulSet + static Retain PV, GHCR pull secret, app secret
mdns/             — mdns-repeater DaemonSet (worker-only), hostNetwork mDNS relay between pod network and host interface
monitoring/       — InfluxDB, Telegraf, Loki (+ ruler, loki-rules-*.yaml rule ConfigMaps), pod-logs (Alloy DaemonSet), syslog-receiver (Alloy, NodePort 30514); all monitoring stack manifests
prometheus/       — kube-prometheus-stack HelmRelease + HelmRepository + grafana-admin secret + custom PrometheusRule (alerting-rules.yaml)
mosquitto/        — Mosquitto deployment, configmap, service
nas-monitor/      — CronJob: SSH to NAS, parse /proc/mdstat, Discord alert
nas-diskio-monitor/ — CronJob (*/5): SSH to NAS as low-priv k8s-monitor, read /proc/diskstats for sdb/sdc/md0, write straight to InfluxDB (no SNMP path exists for NAS disk I/O) — see Monitoring & Alerting, tm task 50cad5c2
nfs/              — NFS provisioner Helm template
opsimath/         — Rails app: web + Solid Queue worker Deployments, bundled Postgres 18 StatefulSet, RWX Active Storage PVC, internal + Tailscale ingress
os-eol-scanner/   — CronJob: weekly Ubuntu LTS EOL check across all nodes, files/auto-closes tm tasks (untagged, human-only — see CVE Patch Management below)
predbat/          — Predbat battery planner (home-assistant ns, in Control since 2026-11-25): Deployment (Recreate), static Retain PV/PVC, Service, internal HTTPS-only Ingress (+ http→https redirect), apps.yaml configMapGenerator (copy of home-assistant's), ha_key secret
pvc-usage-monitor/ — CronJob: real per-PVC usage vs. requested size via NAS-side `du` over SSH, plus a read-only root NFS mount for the database dirs SSH can't read (see Monitoring & Alerting)
registry/         — local container registry (registry:3), target for future custom image builds — see RUNBOOK.md
ring-mqtt/        — ring-mqtt deployment, PVC, service
rsscast/          — rsscast server (articles as audio): single Deployment (web + Solid Queue in Puma), bundled Postgres 18 StatefulSet, static Retain PVs (db, data), Tailscale-only ingress, secret; image via Flux image automation
solar/            — modpoll deployment and Modbus configmap
syncthing/        — SyncThing deployment, PVCs, service, ingress, conflict CronJob
system-upgrade/   — rancher/system-upgrade-controller (upstream/ vendored + kustomize patches); executes k3s-upgrade/'s Plans
k3s-upgrade/      — server-plan + agent-plan: the cluster's declared k3s version (bump both, commit) — see RUNBOOK "Upgrading k3s"
tailscale/        — Flux HelmRelease + HelmRepository (tailscale) + Connector CR
tm/               — tm (task manager) app manifests + Flux image automation
traefik/          — HelmChartConfig customizing k3s's bundled Traefik (allowCrossNamespace, public/publictls entry points) + the publictls :8445 alt LoadBalancer Service
trivy/            — Weekly CVE scanner CronJob; patched-images.yaml tracks custom image forks + reconciliation; release-watch.yaml lists non-image GitHub releases to watch; patched-images/refresh.py rebuilds them weekly (Mac, aswarm)
wallabag/         — Self-hosted read-it-later app (Readwise Reader evaluation, phase 1): deployment, data/images PVCs, internal + Tailscale ingress, secret
webdav/           — hacdias/webdav deployment, PV/PVC, service, internal ingress, Tailscale Funnel ingress, config secret (Zotero PDF sync)
website/          — nginx/PHP StatefulSet, configmaps, ingress; site/index.html is the landing page source (configMapGenerator)
worktree-cleanup/ — clean.py, run on the Mac at the end of each k8s session: removes finished worktrees and their branches (GitOps Principle 8); no manifests
```

## Orienting a New Claude Instance

1. Run `kubectl get pods -A -o custom-columns='NODE:.spec.nodeName,NS:.metadata.namespace,POD:.metadata.name,STATUS:.status.phase' --no-headers | grep -v Completed | sort` to see live pod placement.
2. Check `kubectl get helmrelease -A` for Flux HelmRelease status.
3. Check `kubectl get gitrepository,kustomization,imagepolicy,imageupdateautomation -A` for Flux status — there are ~35 Kustomizations now (one per app + `flux-system`), not one; `flux get kustomizations` is the readable view.
4. The cluster is the source of truth for what's *running*; this repo is the source of truth for what *should* run.
5. Inactive/historical manifests exist locally but are gitignored — they may be stale.
6. SSH: `ssh ubuntu@k8s.local` (master) or directly to any worker (`192.168.0.81`/`.82`/`.83`) — flat network, no hop required.
7. Use `kubectl` locally — do not SSH to k8s.local just to run kubectl.
