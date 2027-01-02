# Cluster Rebuild Runbook

Procedure for rebuilding the homelab k3s cluster from scratch.
The git repo is the source of truth — once Flux is bootstrapped and
the `sops-age` decryption key is in place, everything else is applied
automatically.

## Prerequisites

Tools needed on the Mac:

```sh
brew install kubectl fluxcd/tap/flux age sops
```

Ensure `~/.kube/config` points at the cluster once k3s is up.

---

## Physical & Network Topology

The cluster is a physical tower of Raspberry Pi 4Bs sitting on a small
unmanaged switch (Netgear GS305, 5 ports) at the base — not rack-mounted,
just stacked. This section exists because the network design isn't
discoverable from the manifests alone, and got a genuine architecture
review during the 2026-08-19/22 hard-reboot incident (see "Master
Datastore Backup & Restore" below for the reboot itself) and the OS-EOL
hardware-refresh project it's part of (see git history around
2026-08-22 for the full reasoning).

### Original design (used from cluster inception until 2026-08-22)

- Master (`k8s`) was dual-homed: `wlan0` on the main LAN (`192.168.0.8`,
  DHCP), `eth0` as the gateway for a private switch (`192.168.8.1/24`)
  that only the worker Pis (`k8s-1` = `192.168.8.11`, `k8s-2` =
  `192.168.8.12`) plugged into. Master ran `ip_forward=1` plus a
  `MASQUERADE` rule on `wlan0`, i.e. it was a full NAT gateway/router for
  the worker subnet, not just a passive bridge.
- **Why:** master's LAN uplink was Wi-Fi specifically so the *entire*
  tower (master + hub + both workers) could be physically relocated
  anywhere with Wi-Fi coverage and no wired LAN drop needed at the new
  spot — demonstrated directly on 2026-08-22 when it was moved from
  under the stairs to beside the desk mid-incident.
- **The cost, identified 2026-08-22:** this made master a single point of
  failure for *networking*, not just the control plane — if master (or
  just its Wi-Fi link) went down, the workers didn't just become
  unreachable from the Mac, they lost their gateway entirely (no
  internet/main-LAN egress for cert-manager renewals, Discord webhooks,
  etc.). It also meant **every** node's NFS traffic to the NAS
  (`192.168.0.76`) — not only master's — was funneled through master's
  single Wi-Fi link (`worker → master eth0 → master wlan0 → NAS`), a
  real double-hop-over-Wi-Fi bottleneck that was very likely a
  contributing factor to the severe NFS slowness observed during the
  2026-08-21/22 post-reboot recovery (a plain `ls` on an NFS mount took
  ~4s at one point), on top of the SD-card and NAS-side contention
  identified at the time.

### New design (migration completed 2026-08-22, alongside a full node rebuild)

Flat network: every node (master, `k8s-1`, `k8s-2`, `k8s-3`) connects
directly to the same switch as a peer on `192.168.0.0/24`, no
master-mediated routing. The switch's uplink (port 1 of the GS305) goes
straight to the home router, not through master. Master's own path to
the NAS also moves from Wi-Fi to wired Ethernet, for the same latency/
reliability reason. Final addresses (see Phase 0's "Static IP" section
for the `.8N` convention): master `192.168.0.8`, `k8s-1` `.81`, `k8s-2`
`.82`, `k8s-3` `.83`.

- **Gains:** master is no longer a SPOF for worker networking; every
  node gets a low-latency wired path to the NAS instead of funneling
  through one Wi-Fi link; direct SSH from the Mac to every node (no more
  hopping through master to reach `k8s-1`/`k8s-2`).
- **Cost:** the tower loses the "move it anywhere with Wi-Fi" property —
  it now needs a fixed location with a wired LAN drop, same as any other
  wired device. Accepted deliberately: the wired-NAS-link change alone
  already required a fixed wired location, so the portability benefit of
  the old design was moot regardless of whether the worker network was
  also flattened.
- **Port budget:** the GS305 has 5 ports. Port 1 is the router uplink,
  leaving exactly 4 for the 4 permanent nodes (master + `k8s-1` +
  `k8s-2` + `k8s-3`) — zero spare at steady state. This matters
  specifically for the master-replacement step of a rolling rebuild: the
  safe approach (build/validate the new master Pi alongside the old one
  before cutting over — see "Restoring onto replacement hardware" below)
  needs a 5th connection that doesn't exist once all three other nodes
  are already permanently plugged in. Work around it by either
  temporarily unplugging a worker for the few minutes of validation, or
  validating the new master via a direct Mac connection before the final
  unplug-old/plug-new swap into its permanent port.
- Confirmed live: all four nodes reconciled correctly post-migration,
  including a full master datastore restore onto replacement hardware
  under this new addressing (see "Restoring onto replacement hardware"
  below) and Flux catching up to current git with no network-topology-
  related issues. `CLAUDE.md`'s "Cluster Topology" section has been
  updated to match (old subnet split and SSH-hop requirement removed).

### Resolved deviation: powerline Ethernet hop to the NAS (2026-08-23 → 2026-09-06)

From the 2026-08-22 mid-incident relocation until 2026-09-06 the tower sat
beside the desk rather than under the stairs where the NAS's own switch
segment physically is. Over that window the GS305's uplink back to the
NAS's segment ran over a **powerline Ethernet adapter**, not a plain wired
run — so the "low-latency wired path to the NAS" gain the flat-network
design assumes wasn't actually true, despite every node otherwise being on
a flat `192.168.0.0/24` network as designed.

That powerline hop was the root cause of the recurring
`NodeHighIOWait`/`NodeCriticalIOWait` alerts investigated in tm task
`50cad5c2`: real NAS disk I/O data (via `nas-diskio-monitor/`) showed the
NAS's physical disks well under 10% utilized during a live firing window,
ruling out disk saturation, while ping RTT from every node to the NAS was
elevated and jittery (worst on `k8s-1`: avg 25.5ms/max 61ms/jitter 19ms;
even the "healthy" `k8s-3` saw avg 9ms/max 21ms) — a latency signature
consistent with powerline noise/interference, not network congestion or
NAS disk contention.

**Resolved 2026-09-06:** during the graceful full-cluster shutdown for the
SD-card work, the tower was moved back under the stairs onto the NAS's
direct switch segment and the powerline hop removed. Post-move
verification (all four nodes, 20-packet ping to `192.168.0.76`): avg
0.40–0.50ms / max <1.5ms / jitter <0.35ms — a ~60× latency and ~100×
jitter improvement over the powerline baseline. NFS throughput from the
master's `/mnt/k8s` mount: 61 MB/s write, 99 MB/s read (`dd`, direct I/O).
Node iowait 0–7%. The two Alertmanager silences on
`NodeHighIOWait`/`NodeCriticalIOWait` (renewed 2026-09-03) were expired the
same day. No further latency-diagnosis tooling was needed — the move
resolved it, as expected.

### Router port forwards (inbound from the internet)

Configured in the home router's admin UI (`192.168.0.1`, Technicolor), not
in git. The router selects the destination **by MAC address**, so these
target master's wired `eth0`:

| Public port | → master (`88:a2:9e:bd:35:b5`, `192.168.0.8`) | Traefik entry point | Used for |
|---|---|---|---|
| TCP 80 | **8081** | `public` (HTTP) | cert-manager HTTP-01 challenges for `epigone.ecafe.org` and `zephyr.ecafe.org`; `zephyr` otherwise redirects to https |
| TCP 8123 | **8444** | `publictls` (HTTPS) | Home Assistant at `https://epigone.ecafe.org:8123` |
| TCP 443 | **8445** | `publictls` (HTTPS, same entry point via `traefik/publictls-alt-service.yaml`) | Public read-only all-sky gallery at `https://zephyr.ecafe.org` (`allsky/public-ingressroute.yaml`) |

**Why 443 goes to 8445, not 8444 (2026-11-18, tm 4ad5606d):** the router refuses a
second rule to the same internal port, and 8123 → 8444 already exists. So
`kube-system/traefik-publictls-alt` is a second LoadBalancer Service (port 8445 →
Traefik's named `publictls` container port); klipper svclb listens on 8445 on every
node. It's the same entry point, so the opt-in rule is identical: only routes naming
`publictls` answer on 8445 or 8444 (today epigone and zephyr; epigone therefore also
answers on public 443). Not added to `traefik/helmchartconfig.yaml` because editing
that restarts Traefik.

**Never forward to master's 80/443.** Those are Traefik's `web`/`websecure`, which
serve *every* app by `Host` header. Forwarding there made the whole cluster
internet-reachable (Grafana, Syncthing, the PHP apps…) from 2026-10-14 to
2026-10-24, found during the PHP2Shell response (see
`~/incident-php2shell-20261024/FINDINGS.md`; no compromise found). The `public`/`publictls`
entry points (`traefik/helmchartconfig.yaml`) serve only routes that explicitly
opt in: today the `epigone` IngressRoute, the `allsky-public`/`allsky-public-http`
IngressRoutes (zephyr.ecafe.org) and cert-manager's solver Ingress (via the
ClusterIssuer's `ingressTemplate`). `web`/`websecure` are `asDefault`, so
any new Ingress stays LAN/Tailscale-only unless it names `public`/`publictls`.
**To publish something new, add the entry point to its route deliberately.** Check
with `curl -sk --resolve <host>:8444:192.168.0.8 https://<host>:8444/` (and the
same on 8445): anything other than epigone and zephyr should 404.

Master is the entry point on purpose: the router can forward to only one
host, and master is already the cluster's single, non-interchangeable node,
so this adds no new point of failure while keeping the workers
interchangeable. Traefik's klipper `svclb` listens on every node, master
included, so the forwarded traffic reaches the Traefik pod wherever it
runs. (If inbound traffic ever needs to survive a master outage, the
upgrade is a floating LAN IP via MetalLB L2 on the workers, which needs
`--disable servicelb` on master's k3s.) **Don't pick `…:35:b6`:** that's
master's `wlan0`, which has been down since the flat-network move.

**History, 2026-10-14:** after the 2026-08-22 move, port 80 still pointed at
master's old Wi-Fi MAC (and 8123 needed re-pointing too), so nothing reached
the cluster from outside. Unnoticed until the Let's Encrypt cert for
`epigone.ecafe.org` expired on 2026-10-13: the renewal had been stuck since
09-13, first on cert-manager's in-cluster self-check (NAT hairpin; fixed with
the `epigone.override` in `coredns/coredns-custom.yaml`), then on Let's
Encrypt being unable to reach port 80. **After any network or router change,
recheck these forwards** (e.g. a TCP check from outside via check-host.net,
or `cmctl renew -n epigone epigone.ecafe.org-production` and watch the
challenge). Expiry alerting is tm `d3cc0940`.

---

## Phase 0 — Provisioning a New Node (OS + first boot)

Covers getting a fresh Pi from bare SD card to "SSH-reachable with
passwordless sudo and a stable IP" — everything Phase 1 below silently
assumes already exists. Worked out live during the `k8s-3` build,
2026-08-22.

### 0a. Flash the SD card

Raspberry Pi Imager, current OS list choice: **Ubuntu Server 26.04 LTS**
(64-bit) — Server, not Desktop (headless, no GUI needed); 26.04 because
Ubuntu's April releases are always LTS (20.04, 22.04, 24.04, 26.04) and
using the newest available one maximizes runway before hitting the exact
EOL problem that started this whole rebuild (see git history/commit
messages around 2026-08-19 through 2026-08-22 for that story). Confirmed
live: ships with cgroup v2 by default (`stat -fc %T /sys/fs/cgroup/` →
`cgroup2fs`), which matters — newer k3s/kubelet hard-refuses to start on
cgroup v1, and the fleet's original 20.04 install was cgroup v1.

In recent Imager versions there's no separate gear-icon "Advanced
options" step — for Server images it goes straight from storage
selection into the customisation screen. Set:
- **Hostname**: `k8s-N` (matches existing convention — `k8s`, `k8s-1`,
  `k8s-2`, `k8s-3`, ...)
- **Username**: `ubuntu`, with a password (Imager requires one even
  though SSH will use key auth)
- **Enable SSH**: on, "Allow public-key authentication only", using the
  same public key already authorized on the existing nodes

### 0b. First boot

Boot it connected to the switch. If it doesn't show up on the network
within a few minutes and the green ACT LED shows continuous, evenly-
spaced blinking that never settles or stops — that's ambiguous (it
doesn't match the Pi 4 bootloader's actual error codes, which are
counted flash-groups with pauses between them, not continuous) — **try
a power cycle before assuming a bad flash**. This is exactly what
happened building `k8s-3`: the first boot attempt never came up on the
network at all; a power cycle immediately after fixed it with no
re-flash needed. If it still doesn't come up after a power cycle, HDMI
to any monitor (even a TV) gives a direct read on what's actually
happening — much faster than guessing from LEDs or repeated network
scans.

To find it once booted: try `ping <hostname>.local` first (mDNS/Avahi —
not guaranteed present on Ubuntu Server images, so absence doesn't mean
it's not up), and failing that, a full subnet ping sweep compared
against already-known devices:
```sh
for i in $(seq 1 254); do
  (ping -c1 -W 500 192.168.0.$i >/dev/null 2>&1 && echo "192.168.0.$i alive") &
done; wait
```
Verify any new address is actually the Pi (not a coincidentally-timed
lease from an unrelated device — this cost real time during the `k8s-3`
build, chasing what turned out to be the Ring doorbell) before doing
anything else to it: `ssh ubuntu@<ip> "hostname; stat -fc %T
/sys/fs/cgroup/"`.

**Actually check that hostname, don't just assume it took.** Flashing
several cards back-to-back in Imager makes it easy to reuse/forget to
change the hostname field — happened live building `k8s-1`: it came up
reporting itself as `k8s-2` (a genuine leftover from the previous card's
settings, not a timing fluke like the transient "ubuntu" default seen
on `k8s-2`'s own first boot). Fix with `sudo hostnamectl set-hostname
k8s-N` plus updating the `127.0.1.1` line in `/etc/hosts` to match.

### 0c. Passwordless sudo

Imager-provisioned images do **not** set up passwordless sudo — `sudo`
over a non-interactive SSH session fails with "sudo: interactive
authentication is required" (confirmed live, not just a missing-TTY
issue: `sudo -n` fails outright). This needs one interactive,
password-entering pass per new node — from your own terminal (not
something to route through an agent, since it needs the account
password you set in Imager, not the SSH key):
```sh
ssh ubuntu@<ip>
echo "ubuntu ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/ubuntu-nopasswd
```
Matches how the existing three nodes are already configured. Everything
after this point (static IP, k3s install, ongoing operations) can be
done non-interactively.

### 0d. Static IP

IP scheme on the flat `192.168.0.0/24` network (see "Physical & Network
Topology" above): master is `.8`; workers are `.8N` — `k8s-1` = `.81`,
`k8s-2` = `.82`, `k8s-3` = `.83` (confirmed live 2026-08-22, all three
reimaged/built).

Convention settled on: **both** a DHCP reservation on the router (by
MAC) **and** a static netplan config on the node itself, not one or the
other — matches how master's own `.8` already worked (a long-lived DHCP
reservation) while adding resilience a static config gives that a
router swap/reset wouldn't silently break (the reservation is
router-side state, the netplan file isn't). Set the reservation first
so the node picks it up as a normal DHCP lease, *then* convert to
static — simpler than fighting over an address that's still live via
DHCP.

Note: once a node moves off DHCP entirely, the router's DHCP client
table may keep showing stale/duplicate-looking lease entries for it —
cosmetic, safe to ignore (or manually clear if it's confusing later).

Imager leaves the interface on DHCP; replace
`/etc/netplan/50-cloud-init.yaml`:
```yaml
network:
  version: 2
  ethernets:
    eth0:
      dhcp4: false
      addresses:
        - 192.168.0.8N/24
      routes:
        - to: default
          via: 192.168.0.1
      nameservers:
        addresses:
          - 192.168.0.1
```
then `sudo netplan apply`. **The SSH session you ran that from will hang
or die** — expected, since the interface's address just changed out from
under it; reconnect on the new IP in a fresh session (and expect a
"host key verification failed" / trust-on-first-use prompt for that new
IP even though it's the same host and key — `known_hosts` keys off
address, not identity).

### 0e. avahi-daemon, nfs-common, and the first-boot package flood

Three more one-time things per fresh node, confirmed live rebuilding
all four nodes 2026-08-22:

**`nfs-common` is required on every worker for ANY NFS-backed PVC to
mount, and it is not installed by default.** This is the one that
actually matters most - without it, kubelet fails every NFS mount with
`mount: bad option; for several filesystems (e.g. nfs, cifs) you might
need a /sbin/mount.<type> helper program`, which cascades into nearly
the entire cluster sitting in `ContainerCreating` (or, for the
`registry` pod specifically - see "Recovery storm troubleshooting"
below - `ImagePullBackOff` everywhere else too, since almost nothing
can pull images once the registry itself can't mount its own storage).
`sudo apt-get install -y nfs-common` on every worker before it's
expected to run any stateful workload. Master doesn't strictly need it
(tainted `NoSchedule`, runs no PVC-backed pods) but installing it there
too is harmless and one less thing to remember differently.

**`.local` resolution needs `avahi-daemon` installed explicitly** —
Ubuntu Server 26.04 doesn't ship it running by default, unlike the
fleet's original 20.04 install (which is why `k8s.local` worked
reliably all night on the old master but `k8s-N.local` never resolved
hunting for fresh nodes earlier). `sudo apt-get install -y
avahi-daemon` on every new/reimaged node, master included.

**Expect a large `unattended-upgrades` run blocking `apt-get` on first
boot.** A fresh 26.04 image has months of accumulated patches; the
first automatic security-update pass pulled ~90 packages on every node
built tonight, including `linux-image-raspi` (the kernel) and
`openssh-server` — and can briefly interrupt SSH mid-upgrade. Any
`apt-get install` run before this finishes fails with `Could not get
lock /var/lib/dpkg/lock-frontend`. Check `sudo journalctl -u
unattended-upgrades... | tail` for `All upgrades installed` before
assuming something's actually stuck — it commonly runs a second, quick
follow-up pass right after the first large one, so seeing the lock
held again immediately afterward isn't a new problem. On a Pi's SD
card this whole process took 15-20 minutes per node. It will *not*
trigger an actual reboot on its own at this point — see 0f below,
which is what makes that happen deliberately rather than never.

### 0f. Automatic reboot for security updates

Confirmed live 2026-08-23: `unattended-upgrades` installing a kernel
update does **not** reboot to activate it by default —
`Unattended-Upgrade::Automatic-Reboot` ships `false`. A fresh node sits
with patches installed-but-inactive indefinitely unless this is turned
on explicitly (found live: master and `k8s-1` both had a reboot
pending, from earlier the same night, with nothing ever going to
reboot them). Deploy `node-provisioning/52unattended-upgrades-local.conf`
from this repo — a separate `/etc/apt/apt.conf.d/` drop-in rather than
editing Ubuntu's own shipped `50unattended-upgrades`, so it survives
that package updating itself.

**The reboot time is STAGGERED per node, not one shared value — this
matters, don't skip it.** Every node runs the identical OS image, so a
kernel update needing a reboot lands on all four within the same day
or two almost always; a single shared time would mean master and every
worker rebooting at the exact same instant with zero cross-node
awareness (the mechanism has no concept of "wait for the other node"),
which is a smaller-scale echo of the exact "whole cluster dark at
once" problem this fleet spent 2026-08-19 through -22 dealing with —
caught live during review, not something to reintroduce by accident.
Master goes first so it's stable before any worker needs to rejoin it:
```sh
# master: 05:10, k8s-1: 05:20, k8s-2: 05:30, k8s-3: 05:40 (10min apart,
# comfortably more than the ~1-3min a Pi actually takes to reboot and
# reconnect; moved from 04:15-05:00 on 2026-11-26, tm 6687a9cb)
sed "s/Automatic-Reboot-Time \"05:10\"/Automatic-Reboot-Time \"<this node's time>\"/" \
  node-provisioning/52unattended-upgrades-local.conf > /tmp/local.conf
scp /tmp/local.conf ubuntu@<node>:/tmp/52unattended-upgrades-local.conf
ssh ubuntu@<node> "sudo mv /tmp/52unattended-upgrades-local.conf /etc/apt/apt.conf.d/ && sudo chown root:root /etc/apt/apt.conf.d/52unattended-upgrades-local.conf"
```
Verify with `apt-config dump | grep Automatic-Reboot-Time` per node —
that's apt's own merged view, the same thing `unattended-upgrades`
actually reads, and confirms the value is actually distinct per node,
not accidentally the same file copied everywhere.

**Then deploy the health gate, which does the actual reboot.** Since
2026-11-12 the conf above sets `Automatic-Reboot "false"`. The reboot is
done by `k8s-gated-reboot.timer` at the same per-node slot. It reboots only
if `/run/reboot-required` exists and Prometheus shows every node Ready, no
crash-looping or image-pull-failing containers, and no Running pod stuck
not-Ready. Otherwise it holds and posts a `NodeRebootHeld` alert to
Alertmanager (health-monitor bridges it into a tm task), and retries the
next day. Why: on 2026-11-12 the blind per-node timer rebooted all four
nodes onto kernel 7.0.0-1023-raspi, which broke container AppArmor
(see 0f-bis). k8s-1 broke isfdb-db at 04:32, and k8s-2/k8s-3 rebooted
anyway. Replaying the gate's checks against Prometheus history showed it
would have held k8s-2 at 04:45 (isfdb-db-0 Running, not Ready), and passed
all 56 slots of the 14 nights before.
```sh
# same per-node slot as Automatic-Reboot-Time above
sed "s/OnCalendar=\*-\*-\* 05:10:00 Europe\/London/OnCalendar=*-*-* <this node's time>:00 Europe\/London/" \
  node-provisioning/k8s-gated-reboot.timer > /tmp/k8s-gated-reboot.timer
scp node-provisioning/k8s-gated-reboot.sh node-provisioning/k8s-gated-reboot.service \
  /tmp/k8s-gated-reboot.timer ubuntu@<node>:/tmp/
ssh ubuntu@<node> "sudo install -m 0755 /tmp/k8s-gated-reboot.sh /usr/local/sbin/k8s-gated-reboot \
  && sudo install -m 0644 /tmp/k8s-gated-reboot.service /tmp/k8s-gated-reboot.timer /etc/systemd/system/ \
  && sudo systemctl daemon-reload && sudo systemctl enable --now k8s-gated-reboot.timer"
```
Verify per node: `systemctl list-timers k8s-gated-reboot.timer` shows the
node's own slot, `apt-config dump | grep 'Automatic-Reboot '` says
`"false"`, and `sudo k8s-gated-reboot --dry-run` prints the decision
without posting or rebooting. The gate needs CoreDNS (`10.43.0.10`) and
Prometheus up. If either is down it holds (fail closed), and if
Alertmanager is down too the hold is only in the journal
(`journalctl -t k8s-gated-reboot`).

**These slots are the nightly maintenance window, 05:10–05:55 Europe/London**, done by ~05:45
in practice. Nothing else may be scheduled to start in it, and the battery's protected windows
(02:00–05:00, 16:00–19:00) must stay free of reboots: see `SCHEDULE.md` for the full rules
and the batch schedule, and `LINT.md` for the
CronJob check. Moved here from 04:15–05:00 on 2026-11-26 (tm `6687a9cb`), when Predbat started
driving the battery through the cheap-charge window.

### 0f-bis. AppArmor sysctl: let runc apply container profiles unstacked

Deploy `node-provisioning/99-k8s-apparmor.conf` to `/etc/sysctl.d/` on
every node (it's the same on every node, nothing per-node to change):
```sh
scp node-provisioning/99-k8s-apparmor.conf ubuntu@<node>:/tmp/
ssh ubuntu@<node> "sudo mv /tmp/99-k8s-apparmor.conf /etc/sysctl.d/ && sudo chown root:root /etc/sysctl.d/99-k8s-apparmor.conf && sudo sysctl --system >/dev/null && sysctl kernel.apparmor_restrict_unprivileged_unconfined"
```
Expect `= 0`. It overrides the `= 1` in the apparmor package's
`/usr/lib/sysctl.d/10-apparmor.conf`.

**Why:** confirmed live 2026-11-12. After the nodes rebooted onto kernel
`7.0.0-1023-raspi`, the kernel started converting runc's `change_onexec`
into a stack (dmesg: `change_profile unprivileged unconfined converted
to stacking`). Every container then ran as
`cri-containerd.apparmor.d//&unconfined`. containerd's default profile
only accepts signals from peer `cri-containerd.apparmor.d`, so signals
between processes *inside the same container* were denied, and the
stack also let Ubuntu's host profiles (e.g. `/etc/apparmor.d/mosquitto`)
attach inside containers. Result: mosquitto (and modpoll behind it)
crash-looped, and isfdb-db, opsimath-db and mg-reporting-db never became
ready. The same kernel on 1020 was fine.

The sysctl only affects containers started **after** it's set. A process
still on the stacked label shows `//&unconfined` in
`/proc/<pid>/attr/current`; restart its pod:
```sh
sudo grep -l '//&unconfined' /proc/[0-9]*/attr/current | wc -l   # expect 0
```

### 0g. Local registry mirror config — do this BEFORE the k3s join, not after

**Easy to skip because nothing fails immediately — it only bites once a
pod that needs a fresh image pull actually lands on the node.** Missed
live during the `k8s-1` card swap 2026-08-26: a from-scratch step list
that covered hostname/IP/packages/reboot-timing but not this got all
the way through drain → physical swap → rejoin → `Ready` with no
errors at all, because everything that happened to get scheduled there
early on was already cached from earlier testing. The gap only surfaced
~15 minutes later, mid-`k8s-2` drain, when the rescheduling storm sent
`freshrss`, `kustomize-controller`, `isfdb-adapter`, and others onto the
"fixed" `k8s-1` for the first time and every one of them sat in
`ImagePullBackOff`.

**Two-stage symptom, don't misread the first one:** initially showed
`dial tcp 127.0.0.1:30500: connect: connection refused` — a red herring
that looked identical to the registry pod itself being transiently
unavailable (it *was* mid-reschedule at that exact moment, from the
same drain). Once the registry pod came back `Running` and confirmed
reachable (`curl http://127.0.0.1:30500/v2/` → `200 OK` from the node
itself), the pulls *still* didn't recover — the real error underneath
was `Head "https://127.0.0.1:30500/...": dial tcp 127.0.0.1:30500: i/o
timeout`. Note the `https://` — without this mirror config, containerd
has no reason to know `127.0.0.1:30500` is plain HTTP and defaults to
HTTPS, which just hangs against a server that never speaks TLS. Fixed
live: writing the file below and restarting `k3s-agent` cleared the
backlog within a couple of backoff cycles, no data loss, no other
damage — but it's a clean 15+ minute stall for anything that needs a
first-time pull on the node in the meantime, entirely avoidable by
doing this before the node ever rejoins:

```sh
cat <<'EOF' > /tmp/registries.yaml
mirrors:
  "127.0.0.1:30500":
    endpoint:
      - "http://127.0.0.1:30500"
EOF
scp /tmp/registries.yaml ubuntu@<node>:/tmp/registries.yaml
ssh ubuntu@<node> "sudo mkdir -p /etc/rancher/k3s && sudo cp /tmp/registries.yaml /etc/rancher/k3s/registries.yaml"
```

If the node already joined without it (i.e. this was missed like above), applying it
retroactively still works — just also `sudo systemctl restart k3s-agent` on that node
afterward so containerd picks up the new mirror config immediately rather than waiting for
its own reload timing. See "Local container registry" below for the full explanation of why
`127.0.0.1:30500` (not a specific node's IP) is correct on every node unchanged.

At this point the node is ready for Phase 1's "Worker nodes" section
(or, for a master replacement, the "Restoring onto replacement
hardware" procedure below) — but that needs the rest of the cluster
reachable first if joining an existing one.

---

## Phase 1 — k3s Installation

### Master node

```sh
ssh ubuntu@k8s.local
# Pin to the version in k3s-upgrade/plans.yaml (the cluster's declared k3s version):
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION=v1.36.5+k3s1 sh -
# Copy kubeconfig to Mac
sudo cat /etc/rancher/k3s/k3s.yaml
```

Edit the copied kubeconfig: replace `127.0.0.1` with `k8s.local`, then
save to `~/.kube/config` on the Mac.

### Worker nodes

```sh
# Get the join token from the master
sudo cat /var/lib/rancher/k3s/server/node-token

# On each worker (k8s-1, k8s-2, k8s-3) — flat network, SSH directly, no master hop needed:
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION=<match the master's version> K3S_URL=https://192.168.0.8:6443 K3S_TOKEN=<token> sh -
```

If a worker is rejoining under a hostname that already exists in the (possibly restored)
datastore — e.g. replacement hardware reusing the old node name — see the node-password
gotcha under "Restoring onto replacement hardware" below; it applies here too, not just to
master recovery.

Verify:

```sh
kubectl get nodes
```

### Upgrading k3s (system-upgrade-controller)

Since 2026-10-24 k3s upgrades are GitOps: `system-upgrade/` runs rancher/system-upgrade-controller
(vendored upstream manifests + kustomize patches), and `k3s-upgrade/plans.yaml` declares the
version. **To upgrade, change `version:` in both Plans (same value), commit, push.** The
`server-plan` upgrades master; the `agent-plan`'s `prepare` step holds each worker until master is
done, then does workers one at a time (cordon, drain, upgrade, uncordon, 2-minute settle). ~18-20
minutes per minor on this cluster, ~40s of API unavailability while master's k3s restarts.

Rules (learned on the 1.32.13 → 1.36.5 run, 2026-10-24, ~80 minutes for 4 minors):
1. **One minor at a time.** k3s doesn't support skipping minors. Let a step finish on all four
   nodes and pass the health check before bumping again.
2. **Take a datastore backup first** (`sudo /usr/local/bin/k3s-backup.sh` on master, then integrity
   check, see "Master Datastore Backup & Restore"). The controller runs on this control plane, so
   it can't rescue a master whose own upgrade crash-loops (as happened on 2026-08-19); that's
   still manual recovery.
3. **Check the bundled Traefik chart first.** k3s bumps it with no notice (1.33.13+k3s2 jumped
   v39 → v40), and `traefik/helmchartconfig.yaml` carries the public/publictls entry points that
   keep Home Assistant on the internet. Get the chart version from `manifests/traefik.yaml` at the
   k3s tag, fetch it from `k3s-io/k3s-charts`, and `helm template` it with that tag's values plus
   ours. Entry points and Service ports should come out identical.
4. **Expect ImagePullBackOff while the local registry moves.** `registry` is one replica, and
   every `127.0.0.1:30500/...` image is pulled from it. When its node is drained, pods rescheduled
   at the same moment fail to pull and sit in back-off for minutes. During the 2026-10-24 run,
   pods were retried (deleted) as soon as `http://192.168.0.8:30500/v2/` answered again; 7-8 per
   step. Without that, Home Assistant was down several minutes in step 1.
5. Health check after each step: all nodes Ready on the new version; no pod outside
   Running/Succeeded except the finished upgrade-job pods (they show `Unknown`, expected: k3s
   restarts under them); every Flux Kustomization/HelmRelease Ready; LAN ingress hostnames;
   `https://epigone.ecafe.org:8444` via master = 200 and any other host on 8444 = 404.
6. After the last step, rebuild `k8s-toolbox` on the matching `alpine/k8s:<version>` (bump the
   Dockerfile's `KUBECTL_VERSION`/`KUBECTL_COMMIT` too; see CLAUDE.md) and bump the drain-job kubectl in `system-upgrade/kustomization.yaml` if the cluster
   has moved more than one minor past it.

---

## Phase 2 — NFS Storage

The NFS provisioner expects `192.168.0.76:/mnt/md0/k8s` to be exported
and accessible from all cluster nodes. Verify before proceeding:

```sh
ssh ubuntu@k8s.local "showmount -e 192.168.0.76"
```

### Raising a static PV's size

For a static Retain PV (`<app>/*pv*.yaml` with `volumeName`/`claimRef`), the size is only a budget:
nothing enforces it, and `pvc-usage-monitor` compares usage with the **PV's** capacity. No downtime
and no PVC delete is needed (done live for `opsimath-storage`, 2026-12-28, tm `11afcffa`):

1. Set the new size in both the PV's `capacity` and the PVC's `requests`, commit and push.
2. After Flux applies it, the PVC still shows the old capacity, with an `ExternalExpanding` event:
   it's waiting for a resizer that this StorageClass doesn't have. Finish that step by hand:
   `kubectl patch pvc <name> -n <ns> --subresource=status --type=merge -p '{"status":{"capacity":{"storage":"<size>"}}}'`

A rebuild doesn't need step 2 (the PVC binds at the full size). A PVC's request can't go back below
its recorded capacity.

---

## Phase 3 — Bootstrap Flux

### 3a. GitHub deploy key

Flux needs a write-capable SSH deploy key to push image automation
commits back to the repo.

```sh
# Generate a new keypair (do NOT commit the private key)
ssh-keygen -t ed25519 -f /tmp/flux-deploy-key -N "" -C "flux-system"

# Add the public key to GitHub as a write-capable deploy key:
# https://github.com/ennui2342/k8s/settings/keys
# Key name: flux-system-readwrite
# Allow write access: YES
cat /tmp/flux-deploy-key.pub

# Create the secret in the cluster before bootstrapping
kubectl create namespace flux-system
kubectl create secret generic flux-system \
  -n flux-system \
  --from-file=identity=/tmp/flux-deploy-key \
  --from-file=identity.pub=/tmp/flux-deploy-key.pub \
  --from-literal=known_hosts="$(ssh-keyscan github.com)"
```

### 3b. SOPS age decryption key — MUST be done before Flux reconciles

The age private key lives at `/Volumes/SSD/sync/secure/k8s-flux-age.agekey`.
This must be in the cluster before Flux applies any SOPS-encrypted resources,
otherwise reconciliation will fail on all encrypted secrets.

```sh
kubectl create secret generic sops-age \
  -n flux-system \
  --from-file=age.agekey="/Volumes/SSD/sync/secure/k8s-flux-age.agekey"
```

If the age key file is lost (e.g. new machine without the SSD sync volume mounted),
re-encrypt all `*-secret.yaml` files with a new key before proceeding — see
"Re-keying secrets" below.

### 3c. Bootstrap Flux

```sh
flux bootstrap git \
  --url=ssh://git@github.com/ennui2342/k8s \
  --branch=main \
  --path=./ \
  --private-key-file=/tmp/flux-deploy-key
```

Flux will write `flux-system/gotk-components.yaml` and
`flux-system/gotk-sync.yaml` to the repo (it will push a commit). Keep
`--path=./` — the root `kustomization.yaml` lists only `flux-system/` and
`kustomizations/`, so the bootstrap `flux-system` Kustomization reconciles
the Flux system objects plus the per-app Kustomization CRs (see below), and
those reconcile the app dirs.

### Per-app Kustomizations

Every app directory has its own `Kustomization` CR in `kustomizations/`
(`path: ./<app>`, `prune: true`, `wait: false`, own `decryption:` SOPS block,
`interval: 1h`, minimal `dependsOn`). The `flux-system` Kustomization does
**not** build the app dirs directly. On a from-scratch bootstrap this needs
nothing extra — the CRs are plain manifests reconciled like anything else;
the `dependsOn` graph just orders first-boot. `monitoring/namespace.yaml`
and `home-assistant/namespace.yaml` are in git (they used to be
install-created, off-GitOps).

Adding an app: `kustomizations/<app>.yaml` (copy an existing one) + add it to
`kustomizations/kustomization.yaml`. Never add the app dir to the root
`kustomization.yaml`.

**Migration history (tm `9db56d2e`, 2026-09-06) — NOT a clean rollout.** The
cutover commit combined trimming the root `kustomization.yaml` with flipping
the `flux-system` Kustomization to `prune: false`. That flip can't take
effect in the reconcile that introduces it (the running spec is still
`prune: true` while it computes the garbage-collection set), so `flux-system`
pruned every app resource that had left its scope but not yet had its
`kustomize.toolkit.fluxcd.io/name` label re-owned by the per-app
Kustomization — 6 namespaces (`monitoring`, `home-assistant`, `freshrss`,
`isfdb`, `linkding`, `registry`) and ~25 pods. Recovery: NFS provisioner
scaled to 0 within ~1 min to stop backing-dir deletion, per-app Kustomizations
unsuspended to recreate. Data outcome — intact wherever a static `Retain` PV
backed it (freshrss/linkding/home-assistant/ring-mqtt/InfluxDB and all the
`default`-namespace apps); lost where a dynamic `nfs-client` PV backed it
(`archiveOnDelete: false`): local registry images (re-pushed from the Mac's
Docker cache — `docker push 192.168.0.8:30500/<repo>:<tag>` for each ref in
`git grep 127.0.0.1:30500 -- '*.yaml'`), `isfdb-db` (reseeded via
`isfdb-refresh`), Prometheus TSDB, Loki history, Grafana state.
**If ever redone elsewhere:** land `prune: false` in its own commit, let it
reconcile, THEN trim the root — two commits, not one.

---

## Phase 4 — Watch Reconciliation

```sh
flux get kustomizations --watch
kubectl get pods -A
```

All namespaces should come up within a few minutes in the common case.
For a **full multi-node rebuild specifically** (not just one node
rejoining a stable cluster), expect this to take much longer and to
look alarming before it clears - confirmed live 2026-08-22 rebuilding
all four nodes at once, see "Recovery storm troubleshooting" below.

Check for failures:

```sh
flux logs --level=error
```

### Recovery storm troubleshooting

When many nodes join (or rejoin) at once with empty local image
caches, nearly everything ends up depending on one thing: the single
`registry` pod (one Deployment, one replica - see `registry/` in
CLAUDE.md's service table). This is fine in steady state (containerd's
local image cache means most pulls never hit the registry again once a
node has them), but during a fresh multi-node bootstrap it becomes a
real bottleneck, and the failure mode is confusing because it looks
like dozens of independent problems rather than one:

- **`kubectl get pods -A` shows a wall of `ImagePullBackOff` across
  totally unrelated namespaces simultaneously.** Don't chase these
  individually - check the `registry` pod itself first
  (`kubectl get pods -n registry -o wide`). If it's not `1/1 Running`,
  that's very likely the actual root cause for most of the list.
- **If the registry pod itself is stuck `ContainerCreating`**, check
  its own mount events (`kubectl describe pod -n registry ...`) - this
  is where the `nfs-common` gap above was actually found live.
- **If the registry pod is `Running` but pulls through it are still
  slow/hanging**, check its own logs for response times:
  `kubectl logs -n registry -l app=registry --tail=30` - a manifest
  fetch (small JSON, should be near-instant) taking many seconds
  (confirmed live: 15.6s) means its own NFS-backed storage is under
  contention from the same NAS load every other node's PVC mounts are
  generating simultaneously. Not a bug, just genuine load from the
  whole cluster hitting NFS at once - it clears as the storm settles,
  no fix to apply beyond patience.
- **Once the actual blocker (registry, an NFS-common gap, etc.) is
  fixed, don't wait out individual pods' exponential image-pull
  backoff** - `kubectl delete pod` on the stuck ones forces an
  immediate retry instead of waiting up to 5 minutes for the next
  scheduled attempt. Safe for anything managed by a
  Deployment/DaemonSet/StatefulSet/CronJob, which is everything here.
- **A one-off "`dial tcp: lookup <host>: Try again`" for an external
  (non-local-registry) pull is usually a transient DNS hiccup**, not a
  real outage - confirmed live pulling `registry:2` itself from Docker
  Hub. A direct `curl` to the same host succeeding while the pod stays
  in backoff confirms it was transient; delete the pod to retry rather
  than debug DNS further.
- **`flux-system`'s own pods (`kustomize-controller` etc.) are subject
  to all of the above too** - Flux won't catch up to the current git
  commit (`kubectl get kustomization flux-system -n flux-system` will
  keep showing an old `Applied revision`) until `kustomize-controller`
  itself is actually `Running`, which depends on the same registry
  chain. This is why "Flux hasn't reconciled yet" during a big rebuild
  usually isn't a Flux problem at all - check the registry/pull chain
  first.

Flux manages the full stack including cert-manager (via `cert-manager/helmrelease.yaml`)
and the Tailscale operator (via `tailscale/helmrelease.yaml`) — no manual Helm installs
needed. cert-manager will begin issuing the `epigone.ecafe.org` TLS certificate
automatically via the `letsencrypt-prod` ClusterIssuer once it is running.
Flux also applies `traefik/helmchartconfig.yaml`, which patches the k3s-bundled Traefik
to enable `providers.kubernetescrd.allowCrossNamespace` (needed by `epigone/`'s
IngressRoute) — this triggers a one-time Traefik pod restart.

---

## Phase 5 — Post-Bootstrap Checks

### Grafana admin password

The admin credentials are in `prometheus/grafana-admin-secret.yaml` (SOPS-encrypted),
applied automatically by Flux. The kube-prometheus-stack chart reads them from the
`grafana-admin` secret — no manual steps needed.

### Grafana dashboards and datasources

Grafana is managed by kube-prometheus-stack (`prometheus/helmrelease.yaml`).

- **Community dashboards** (Node Exporter Full, Kubernetes Cluster, Loki, NFS) are downloaded
  from grafana.com at deploy time via `dashboards.default` in the HelmRelease values.
- **Custom dashboards** (Solar, Observatory, NAS Monitor, Weather Station) are provisioned via
  ConfigMaps in `dashboards/` with label `grafana_dashboard: "1"` — the Grafana sidecar
  picks them up automatically.
- **Datasources** (Prometheus, InfluxDB, Loki) are configured in the HelmRelease values.

To update a custom dashboard: edit in the UI, export the JSON, update the ConfigMap in
`dashboards/dashboard-<name>.yaml`, and commit. The sidecar reloads without a pod restart.

### Local container registry

`registry/deployment.yaml` deploys `registry:3.1.5` (`registry:2` until 2026-12-09; NFS-backed PVC, NodePort 30500) as the
target for locally-built custom/CVE-patched images going forward, replacing the `docker
save` / `scp` / `k3s ctr images import` workflow used throughout this repo's history (see
`### ISFDB mirror` below, and every entry in
`trivy/patched-images.yaml` — all still on the old workflow as of 2026-07-27, migrating
opportunistically on each one's next rebuild rather than all at once).

Two steps here are **not** managed by Flux/GitOps and must be redone by hand on a fresh
cluster — they're node-local and workstation-local config, outside Kubernetes' object model
entirely:

**1. Containerd trust, on every node (master + all three workers):**

Every node is directly SSH-reachable now (flat network, see "Physical &
Network Topology" above) — no more hopping through master to reach the
workers. For a **new or reimaged** node this is Phase 0's own step 0g
(registries.yaml written before the k3s join, so it's picked up on
first start with no restart needed) — see that section for the full
story on what happens if it's skipped, confirmed live 2026-08-26. This
version is for re-applying it on a node that already joined without it:

```sh
cat <<'EOF' > /tmp/registries.yaml
mirrors:
  "127.0.0.1:30500":
    endpoint:
      - "http://127.0.0.1:30500"
EOF

for host in 192.168.0.8 192.168.0.81 192.168.0.82 192.168.0.83; do
  scp /tmp/registries.yaml ubuntu@$host:/tmp/registries.yaml
  ssh ubuntu@$host "sudo mkdir -p /etc/rancher/k3s && sudo cp /tmp/registries.yaml /etc/rancher/k3s/registries.yaml"
done
ssh ubuntu@192.168.0.8 "sudo systemctl restart k3s"
for host in 192.168.0.81 192.168.0.82 192.168.0.83; do
  ssh ubuntu@$host "sudo systemctl restart k3s-agent"
done
```

The endpoint is deliberately `127.0.0.1:30500`, not a specific node's IP — a NodePort
service is reachable via *every* node's own address including localhost, regardless of
which node the registry pod actually lands on, so the same config file is correct
unchanged on all three nodes rather than needing to know/hardcode where the pod is
scheduled.

**2. Docker Desktop trust, on the Mac (for `docker push` from the build machine):**

Add to `~/.docker/daemon.json`:
```json
"insecure-registries": ["192.168.0.8:30500"]
```
(`192.168.0.8` is the master's LAN IP / `k8s.local` — a real address, unlike the
node-local `127.0.0.1:30500` above, since the Mac isn't a cluster node.) Then either
Docker Desktop → Settings → Docker Engine → **Apply & Restart**, or quit/relaunch Docker
Desktop from the CLI — either way this restarts the whole Docker daemon, briefly stopping
*every* currently-running container on the Mac, not just anything k8s-related. Check what
else is running first (`docker ps`) and confirm before restarting; containers without a
`restart: unless-stopped`/`always` policy won't come back on their own afterward.

Both are genuinely one-time per node/machine — plain HTTP + anonymous access, deliberately
simple since this registry is never reachable outside the LAN.

**New image workflow, once both are set up:**
```sh
docker build -t 192.168.0.8:30500/<name>:<tag> .
docker push 192.168.0.8:30500/<name>:<tag>
```
Then in the manifest, reference `127.0.0.1:30500/<name>:<tag>` (matching the containerd
mirror config — not the `192.168.0.8` address used for the push, that's Mac-only) with
`imagePullPolicy: IfNotPresent`. No SSH, no per-node `ctr images import`, kubelet just
pulls it the normal way on whichever node schedules the pod.

**If `docker push` fails with a TLS/EOF error** (curl to `http://192.168.0.8:30500/v2/`
works fine, but the push tries `https://` and fails) — `~/.docker/daemon.json` having the
`insecure-registries` entry isn't enough on its own; Docker Desktop only actually applies
it after **Settings → Docker Engine → Apply & Restart** (or a full quit/relaunch), which
restarts the whole daemon and silently kills every Mac-side container that doesn't have a
`restart: unless-stopped`/`always` policy (confirmed live 2026-08-14: would have taken down
unrelated long-running dev containers with no restart policy). Rather than restart Docker
Desktop just to push one image, push via a disposable `crane` container instead — it takes
an explicit `--insecure` flag per-invocation, no daemon config needed:
```sh
docker save 192.168.0.8:30500/<name>:<tag> -o /tmp/image.tar
docker run --rm -v /tmp/image.tar:/image.tar \
  gcr.io/go-containerregistry/crane:v0.22.1 \
  push /image.tar 192.168.0.8:30500/<name>:<tag> --insecure
```
Check `docker ps` for anything without a restart policy before ever restarting Docker
Desktop for an unrelated reason, same caution as the containerd-trust step above.

Registry storage has no automatic garbage collection — the registry never deletes old
tags/layers on its own. Not a problem yet at this repo's current image count/churn, but
worth knowing before the 20Gi PVC fills up someday (`registry garbage-collect`, run inside
the pod, is the standard fix — `REGISTRY_STORAGE_DELETE_ENABLED=true` is already set to
allow this).

### Tailscale

The operator is deployed via `tailscale/helmrelease.yaml`. OAuth credentials
are read from the SOPS-encrypted `operator-oauth` secret via `valuesFrom` —
no manual steps needed. After the operator pod comes up, approve any new
Tailscale devices in the admin console if they are new machine keys.

Every proxy the operator creates (the `*-ts` Ingresses, the webdav Funnel, the
Connector) uses the `default-workers` ProxyClass (`tailscale/proxyclass.yaml`,
set as `proxyConfig.defaultProxyClass` and on the Connector): soft worker
affinity plus a soft hostname spread, since the operator renders those
StatefulSets itself and nothing else can give them LINT's affinity. Editing it
restarts every ts-* proxy, so do it in the 22:00-01:10 window.

### SyncThing

SyncThing config is persisted on NFS (`/mnt/md0/sync/config`), so device
identity and folder config survive a cluster rebuild without any extra steps.
Verify the pod is up and the web UI is reachable at `syncthing.k8s.ecafe.org`.

**Versioning: trashcan, 30-day cleanout, on all 7 folders** (`Documents`, `Morat`,
`secure`, `projects`, `hobbies`, `writing`, `Pictures`) — set 2026-08-26 after a
mass-delete incident (see the playbook below) wiped a directory with no way to
recover it. **This is config-only, not GitOps-managed** — it lives in
`config.xml` on the config PVC like device identity above, so it survives a
normal cluster rebuild, but a full config-PVC loss/restore-from-scratch would
silently lose it (no manifest in this repo would tell you it's missing). Verify
after any config restore:

```sh
POD=$(kubectl get pods -n default -o name | grep syncthing)
KEY=$(kubectl exec -n default "$POD" -- sh -c "grep -oE '<apikey>[^<]*</apikey>' /config/config.xml | sed 's/<[^>]*>//g'")
kubectl exec -n default "$POD" -- sh -c "curl -s -H 'X-API-Key: $KEY' http://localhost:8384/rest/config/folders" \
  | python3 -c "import json,sys; [print(f['label'], f['versioning']['type'], f['versioning']['params']) for f in json.load(sys.stdin)]"
```

Re-apply per folder if any show `type: ""`:

```sh
curl -s -X PATCH -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"versioning":{"type":"trashcan","params":{"cleanoutDays":"30"}}}' \
  http://localhost:8384/rest/config/folders/<folder-id>
# note: this PATCH reliably reports a client-side curl timeout (exit 28,
# HTTPSTATUS:000) even when it succeeds server-side, worse on larger folders
# (Pictures took ~90s) — always verify with the GET above rather than trusting
# the curl exit code.
```

### ISFDB mirror

`isfdb/adapter-deployment.yaml` and `isfdb/refresh-cronjob.yaml` reference a **locally built
image pushed to the local registry** (`127.0.0.1:30500/isfdb-mirror:<version>`,
`imagePullPolicy: IfNotPresent`) — see "Local container registry" above. Source
is the standalone public repo `github.com/ennui2342/isfdb-adapter` (a clean reference
implementation anyone can self-host — see its own `CLAUDE.md`/`README.md`), not anything embedded
in this repo. On a cluster rebuild, before the adapter/CronJob pods can schedule, clone (or reuse
an existing `~/projects/isfdb-adapter` checkout), build, and push:

```sh
cd ~/projects/isfdb-adapter   # or: git clone https://github.com/ennui2342/isfdb-adapter.git && cd isfdb-adapter
TAG="1.$(date +%Y%m%d).$(date +%H%M)"
docker build -t 192.168.0.8:30500/isfdb-mirror:$TAG .
docker push 192.168.0.8:30500/isfdb-mirror:$TAG
```

Then update `isfdb/adapter-deployment.yaml` and `isfdb/refresh-cronjob.yaml`'s `image:` to
`127.0.0.1:30500/isfdb-mirror:$TAG`, commit, push, let Flux reconcile. Every rebuild gets its own
tag (see global `~/.claude/CLAUDE.md`'s versioned-release convention) rather than reusing a
floating `local` tag — that's what previously made this image invisible to `trivy`'s
reconcile-scanner (no parseable version to compare against) and made it impossible to tell which
build was actually deployed.

Config (`MARIADB_ROOT_PASSWORD`, `ISFDB_WIKI_USERNAME`, `ISFDB_WIKI_PASSWORD`) stays as-is —
`isfdb/isfdb-secret.yaml` (SOPS-encrypted) is unaffected by where the image source lives; it's
passed into the built image as env vars by the Deployment/CronJob either way.

The MariaDB PVC is empty on a fresh cluster — trigger an initial import manually rather than
waiting for the Monday 02:00 run:

```sh
kubectl create job --from=cronjob/isfdb-refresh isfdb-refresh-manual -n isfdb
```

**This takes 20-25 minutes** (confirmed on a live run — was 34 minutes before `refresh.py` started
filtering the dump down to the 11 tables `adapter.py` actually queries, dropping the ~65 MediaWiki
editing/moderation tables — user accounts, edit history, view-count analytics — that make up
roughly half the dump's rows but are never read), almost entirely spent importing into NFS-backed
MariaDB (`activeDeadlineSeconds: 3600` accounts for this with headroom — don't shrink it below
~30 min, an earlier tighter budget got killed mid-import on the first live run). A failed/killed
run is harmless — the atomic swap in `refresh.py` only happens after the staging import passes a
row-count sanity check, so it just leaves the mirror empty (fresh cluster) or last week's data
(routine refresh) rather than serving partial data.

**Where the dumps come from, and when a failure needs action.** `refresh.py` reads ISFDB's public
shared Backups folder on Google Drive,
<https://drive.google.com/drive/folders/1AYZeKh4Jmv1FRQjrFYDPCv78aQfICohP> since 2026-12-05 (files
`backup-MySQL-55-YYYY-MM-DD.zip`; sort by name to see the newest). It replaced the old ISFDB wiki
scrape once the wiki started blocking bots. Two things to know, from Mark (2026-11-29):

- **Gaps are normal.** ISFDB posts roughly weekly, but the folder's history has gaps of a week or
  two. `refresh.py` fails on purpose when the newest dump is over `MAX_BACKUP_AGE_DAYS` (14) old,
  which raises `KubeJobFailed` and a health-monitor task. A first or second missed week is
  "keep an eye on it", not a fault: last week's data stays live, and the next Monday 02:00 run picks up
  a new dump if one has been posted.
- **The folder can move without notice**, and the refresh follows it. ISFDB keeps the current
  folder's link on <https://isfdb.blogspot.com/p/backups.html> (since 2026-12-05). When
  `BACKUPS_FOLDER_ID` has nothing newer than 14 days (or can't be listed), `refresh.py` reads that
  page: if it still links to the same folder, it's a gap (above) and the run fails with "page still
  links to this folder"; if it links to a new folder with a fresh dump, the run uses it and posts
  "ISFDB's backups have moved" to `#opsimath`. Then update `BACKUPS_FOLDER_ID` in
  `~/projects/isfdb-adapter/refresh.py` and rebuild, so runs stop taking the detour. If the page
  itself can't be read or parsed, the error says so: check the page by hand (isfdb-adapter PR 14,
  tm `353ccc90`; until that's deployed, a move still needs the manual update).

ill lists fine.

Seen 2026-11-29: newest dump 2026-11-14, nothing for 11-21 or 11-28 (tm `e732cbf1`).

### opsimath

Fully automated as of 2026-08-06, same pattern as `tm/` — **not** the manually-built
local-registry pattern used by ISFDB. Source is the standalone public repo
`github.com/ennui2342/opsimath` (Rails 8.1 / Ruby 4.0 / Postgres 18); its own
`.github/workflows/build.yml` builds and pushes a real monotonic version tag
(`1.YYYYMMDD.RUNNUMBER`) to `ghcr.io/ennui2342/opsimath` on every push to `master`. Flux's own
image automation (`flux-system/opsimath-image-automation.yaml`: `ImageRepository` scans every 5m,
`ImagePolicy` picks the newest semver tag, `ImageUpdateAutomation` commits the updated tag back to
`opsimath/web-deployment.yaml`/`worker-deployment.yaml` via the `$imagepolicy` Setter markers next
to each `image:` line) picks it up and redeploys automatically — no manual build/push/redeploy
step for routine updates, `tm/`'s own RUNBOOK entry doesn't exist for the same reason.

**Only needed on a from-scratch cluster rebuild, before Flux's image automation has ever run once**
(nothing to scan/update yet): manually build and push a first image so the Deployments have
something to pull —

```sh
cd ~/projects/opsimath   # or: git clone https://github.com/ennui2342/opsimath.git && cd opsimath
TAG="1.$(date +%Y%m%d).$(date +%H%M)"
docker build -t 192.168.0.8:30500/opsimath:$TAG .
docker push 192.168.0.8:30500/opsimath:$TAG
```

Then update `opsimath/web-deployment.yaml` and `opsimath/worker-deployment.yaml`'s `image:` (both
Deployments' main container plus the worker's `wait-for-schema` initContainer — three lines total,
keep the `$imagepolicy` Setter comment intact on each) to `127.0.0.1:30500/opsimath:$TAG`, commit,
push, let Flux reconcile. Once CI has pushed a real tag to GHCR and the image automation has run at
least once, this manual path shouldn't be needed again — the Setter markers mean Flux will happily
overwrite whatever tag is there, local-registry or GHCR, with the newest GHCR one on its next scan.

**`RAILS_MASTER_KEY` must come from `~/projects/opsimath/config/master.key`** (gitignored in that
repo, never committed anywhere) — it decrypts `config/credentials.yml.enc`, which holds
`secret_key_base` plus real Goodreads/Discord bot secrets. On a fresh cluster rebuild, re-derive
`opsimath/opsimath-secret.yaml`'s `RAILS_MASTER_KEY` from that same local file (read it directly
into the SOPS-encrypt step, never echo it to a terminal or intermediate file) — `APP_DATABASE_PASSWORD`
can just be freshly generated, it only needs to match what's set on the bundled Postgres instance.
`DISCORD_WEBHOOK` and `GOOGLE_BOOKS_API_KEY` come from `~/projects/opsimath/.env`.

**Postgres 18 gotcha, confirmed live 2026-08-05 (same one opsimath's own `docker-compose.yml`
already documents):** if the `opsimath-db` pod's *first-ever* boot gets interrupted mid-`initdb`
(pod killed/rescheduled before initialization finishes), Postgres sees a non-empty but incomplete
data directory on restart and skips re-running init — silently leaving `pg_hba.conf` without the
`host all all all scram-sha-256` line pod-to-pod connections need, so every other pod's connection
fails with `no pg_hba.conf entry for host ..., no encryption`, permanently, until the data
directory is wiped. If this happens: `kubectl delete pod opsimath-db-0 -n opsimath && kubectl
delete pvc data-opsimath-db-0 -n opsimath` (safe pre-data; the StatefulSet recreates both) and let
it initialize fresh, uninterrupted this time — check `kubectl exec -n opsimath opsimath-db-0 --
cat /var/lib/postgresql/18/docker/pg_hba.conf` afterward for that line before assuming it's fixed.

### mg-reporting

Worker-only Rails 8.1 + Solid Queue app (Competitor Watch), same CI + Flux image automation
pattern as opsimath (`flux-system/mg-reporting-image-automation.yaml`), with two differences:

- **Private repo and private image.** `ghcr.io/ennui2342/mg-reporting` needs auth to pull *and* to
  scan. Two SOPS `docker-registry` secrets carry the same read:packages-only classic PAT
  (`GHCR_READ_TOKEN` in `~/projects/mg-reporting/.env`, username `ennui2342`):
  `mg-reporting/ghcr-pull-secret.yaml` (`ghcr-pull`, the pod's `imagePullSecrets`) and
  `flux-system/mg-reporting-ghcr-secret.yaml` (`mg-reporting-ghcr`, the `ImageRepository`'s
  `secretRef`). If the PAT is rotated or expires, regenerate both. Never echo the token:
  ```sh
  TOK=$(grep '^GHCR_READ_TOKEN=' ~/projects/mg-reporting/.env | cut -d= -f2-)
  kubectl create secret docker-registry ghcr-pull -n mg-reporting --docker-server=ghcr.io \
    --docker-username=ennui2342 --docker-password="$TOK" --dry-run=client -o yaml \
    | grep -v creationTimestamp > mg-reporting/ghcr-pull-secret.yaml
  sops --encrypt --in-place mg-reporting/ghcr-pull-secret.yaml   # same again for flux-system/mg-reporting-ghcr
  ```
  `mg-reporting/mg-reporting-secret.yaml` holds `APP_DATABASE_PASSWORD` and `SECRET_KEY_BASE`
  (generate fresh with `openssl rand -hex`; the DB password only has to match the bundled
  Postgres) plus the API/Gmail keys and `DIGEST_TO`, copied from that same `.env`.
- **No web pod.** The worker runs `args: ["bin/jobs"]`, and the image's `docker-entrypoint` runs
  `db:prepare` first. Keep it `args`, not `command`: `command` replaces the ENTRYPOINT and would
  skip `db:prepare`.

**Static PV dir:** `/mnt/md0/k8s/mg-reporting-db` was created by hand before first apply
(`ssh -p 9222 ennui2342@192.168.0.76 'mkdir /mnt/md0/k8s/mg-reporting-db && chmod 777
/mnt/md0/k8s/mg-reporting-db'`, matching the other static-PV dirs; the Postgres entrypoint chowns
it). On a rebuild the dir and data already exist on the NAS, so there's nothing to do.

**Bring-up order (first deploy, 2026-11-11):** the worker was committed at `replicas: 0`. The
production DB must be loaded from the dev DB (a separate interactive task) before the worker's
first scheduled collector run (06:20 Europe/London daily), or it baselines an empty registry. That
task scales the Deployment to 1 in git. On a cluster rebuild where the NAS data survived, the
worker can go straight to 1.

### birdbox (nest box watcher)

Always-on watcher for the Green Feathers nest box camera (source `github.com/ennui2342/birdbox`,
`watcher/`; design in that repo's `DESIGN.md`). Same CI + Flux image automation pattern as
home-energy (`flux-system/birdbox-image-automation.yaml`, public image
`ghcr.io/ennui2342/birdbox-watcher:1.YYYYMMDD.RUN`, arm64).

- **Depends on Frigate on the Mac Studio**, not the camera: it reads `birdbox_sub` (360p) and
  `birdbox` (1080p + audio) from Frigate's go2rtc at `rtsp://192.168.0.100:8554/...` (pods can't
  resolve `mac-studio.local`). If the Mac or Frigate is down, the watcher exits after 60 s of no
  data and crash-loops: that's the intended alert, not a bug.
- **Writes:** InfluxDB database `birdbox` (created by the watcher on start, `WITH DURATION INF`:
  measurements `activity`, `audio`, tag `mount`); Postgres `birdbox-db` (tables `episodes`,
  `stills`, `labels`, created on start); files on the `birdbox-data` PV under `mount-N/`; MQTT
  `birdbox/#` with HA discovery (`homeassistant/.../birdbox/...`).
- **Keep forever.** The data PV is the training set for a future box-specific model. Don't prune
  it for space without a decision; see DESIGN.md's retention table.
- **Mount version.** On any rehang or camera rotation: bump `BIRDBOX_MOUNT` in
  `birdbox/watcher-deployment.yaml`, redraw `birdbox/regions.json` (and Frigate's `birdbox` zones)
  from pinned day + IR frames.
- `birdbox/birdbox-secret.yaml`: `APP_DATABASE_PASSWORD` only (generate with `openssl rand -hex
  24`; it only has to match the bundled Postgres).

**Static PV dirs:** `/mnt/md0/k8s/birdbox-db` and `/mnt/md0/k8s/birdbox-data`, created by hand
(mode 777) before first apply, same as mg-reporting. On a rebuild they already exist.

**Renderer and the Nest box tab (2026-12-05).** `birdbox-render-live` (every 15 min) and
`birdbox-render-nightly` (02:10) write `public/` and `state/` on the data PV; `birdbox-web` serves
the page + `public/` only, and the allsky nginx proxies `https://zephyr.ecafe.org/nestbox/` to it
(`allsky/configmap.yaml`, resolved per request so a missing birdbox-web never stops the allsky
pod), with `/nestbox` on zephyr's allowlist and a `nestbox` entry in `allsky/zephyr-shared/nav.js`.
- **Page changes:** edit `~/projects/birdbox/site/index.html`, copy it to `birdbox/site/index.html`
  here (the configMapGenerator hash rolls birdbox-web).
- **Re-render a day** (e.g. after a detector fix): delete `public/days/<date>/` on the PV; the next
  nightly run rebuilds it (catch-up window 14 days). It won't re-post that day's digest unless
  the day is yesterday.
- **Discord:** `#birdbox` via `DISCORD_WEBHOOK` in `birdbox-secrets`. The **watcher** posts one
  message per bout of visits and edits it as the bout continues (state `state/bout.json`), plus
  milestones (`state/milestones.json`; delete a key to re-arm it). The **nightly renderer** posts
  the digest for yesterday if it had any visits. A Discord failure is logged and never stops
  the watcher.

### rsscast

Rails server (source `github.com/ennui2342/rsscast`, `server/`), same CI + Flux image automation
pattern as birdbox (public image `ghcr.io/ennui2342/rsscast-server:1.YYYYMMDD.RUN`, arm64). Web and
scheduled jobs share one process, so there's one Deployment and never more than one replica.

- **Static PV dirs:** `/mnt/md0/k8s/rsscast-db` and `/mnt/md0/k8s/rsscast-data`, created by hand
  (mode 777) before first apply, same as mg-reporting. On a rebuild they already exist. Losing
  `rsscast-data` costs a few nights of audio; the database holds the listening history.
- **Secret:** values come from `~/projects/rsscast/.env` (names in CLAUDE.md's secrets list).
- **Changing `DATABASE_PASSWORD`:** Postgres reads the secret only when it first creates its
  database, so changing the secret alone locks the server out. Run
  `ALTER ROLE rsscast PASSWORD '...'` with the old password, then straight away push the new secret
  with a `checksum/secrets` bump. Pass the values on stdin, never as arguments, and keep clear of
  the :07 collection.
- **Settings aren't in git.** A new, empty database collects nothing until rsscast loads its sources
  through the API (`script/load-settings` in its repo).
- **Check it:** `curl https://rsscast.tail611131.ts.net/ready` from the tailnet, and
  `kubectl logs -n rsscast deploy/rsscast-server | grep CollectJob` after :07.
- **Alerts:** `RsscastAlert` (its own `[Alert]` lines, `monitoring/loki-rules-rsscast.yaml`), the
  Rails job alerts below, and the default pod alerts if it's down.

### indi-allsky (all-sky camera)

`allsky/` is the web/SyncAPI side of indi-allsky, which the garden camera Pi uploads to. The
image is `ghcr.io/ennui2342/indi-allsky-web:<tag>`, CI-built from `ennui2342/indi-allsky-web`
(upstream's own `docker/Dockerfile.gunicorn` at the commit in that repo's `UPSTREAM_REF`, plus
`expire.sh`). There is no Flux image automation for it: **upgrade it together with the Pi**, so
both sides speak the same SyncAPI. Bump `UPSTREAM_REF` there, let CI push a tag, change the tag in
both `allsky/web-deployment.yaml` and `allsky/expire-cronjob.yaml`, then upgrade the Pi to the same
commit.

**Static PV dirs** were created by hand before first apply, the same as the other static-PV dirs:
```sh
ssh -p 9222 ennui2342@192.168.0.76 'for d in indi-allsky-db indi-allsky-images indi-allsky-state indi-allsky-meteors; do
  mkdir /mnt/md0/k8s/$d && chmod 777 /mnt/md0/k8s/$d; done'
```
On a rebuild where the NAS data survived, there's nothing to do. `indi-allsky-state` holds the
Flask-Migrate folder, and it has to stay consistent with `indi-allsky-db`. Restore or wipe the two
together, never one alone.

(`indi-allsky-meteors` was added 2026-11-23 for the `allsky-meteors` CronJob, below.)

**allsky-meteors** (`allsky/meteors-cronjob.yaml`, tm a2316080): meteor scorer, image
`ghcr.io/ennui2342/allsky-meteors:<tag>` (public repo `ennui2342/allsky-meteors`, CI-built, tag
moved by Flux image automation, `flux-system/allsky-meteors-image-automation.yaml`). Every 10 min it scores the frames added since the last pass,
read-only on the DB (`image`/`tle_data` SELECTs, as the app user `indi_allsky_own`) and the images PVC,
and writes sqlite + crops to the `allsky-meteors` PVC (`/data`). Its config (`meteors.json`, incl. the
site location, and `detect_mask.png`) is the `allsky-meteors-config` configMapGenerator from
`allsky/meteors-config/` (master copy `~/projects/allsky/meteors-deploy/`). Rescore one night:
```sh
kubectl -n allsky create job meteors-night --from=cronjob/allsky-meteors --dry-run=client -o json \
  | jq '.spec.template.spec.containers[0].args = ["night","2026-11-22","--force"]' | kubectl create -f -
kubectl -n allsky logs -f job/meteors-night
```

**First start** takes about 2 minutes: start_gunicorn.sh sleeps 60s "waiting on database", then
runs `flask db init` (first time only), `flask db revision --autogenerate` and `flask db upgrade`,
and creates the first admin user from `INDIALLSKY_WEB_USER`/`INDIALLSKY_WEB_PASS` if there's none yet.
The gunicorn startupProbe allows 10 minutes for this.

**Known log noise, harmless:** every log call prints a `--- Logging error ---` traceback, because
the app also logs to syslog and the image symlinks `/dev/log` to `/dev/null`. `Unable to get
CONFIG_ID` is logged on page loads because only a local capture process ever writes that state,
and this server has none.

**SyncAPI user for the Pi.** The admin password is `INDIALLSKY_WEB_PASS` in `allsky-secrets`
(`kubectl get secret allsky-secrets -n allsky -o jsonpath='{.data.INDIALLSKY_WEB_PASS}' | base64 -d`).
The sync user's API key is printed once, so put it straight onto the Pi:
```sh
kubectl exec -n allsky deploy/allsky-web -c gunicorn -- bash -c 'cd /home/allsky/indi-allsky &&
  source /home/allsky/venv/bin/activate &&
  ./misc/usertool.py adduser -u syncuser -p "$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")" -f "SyncAPI (camera Pi)" -e syncuser@allsky.local &&
  ./misc/usertool.py setadmin -u syncuser &&
  ./misc/usertool.py genapikey -u syncuser'
```
`setadmin` is required, not a convenience: since upstream `9cbc74e2` (image `1.20261223.11`) the server
refuses uploads from a user that isn't active, staff or admin, and holding an API key, and a non-admin
also needs the camera's UUID in `sync_camera_uuids`, which no tool sets.
`genapikey` replaces the previous key, so it can also be used to rotate the key. Run
`./misc/usertool.py list` the same way to see the users.

**Retention:** nothing on a SyncAPI receiver expires files by itself, so the `allsky-expire`
CronJob (12:00 Europe/London) runs `expire.sh` (images 30 days, videos 365 days). To run it
by hand: `kubectl create job -n allsky --from=cronjob/allsky-expire allsky-expire-manual`.

#### All-sky camera log alerts (tm 1f493a81)

The Pi (`indi-allsky.local`, 192.168.0.121) ships its syslog with rsyslog `omfwd` (TCP,
`RSYSLOG_SyslogProtocol23Format`, octet-counted) to **`192.168.0.8:30514`**, the NodePort of
`monitoring/syslog-receiver` (Grafana Alloy, `monitoring/syslog-receiver.yaml`). Any node IP
works. It is LAN-only: the router doesn't forward it and the Tailscale Connector only advertises
the pod and service CIDRs. The Pi-side file is `~/projects/allsky/tools/rsyslog-05-remote-loki.conf`.

Loki labels: `job="syslog"`, `host` (syslog HOSTNAME, `indi-allsky` for the Pi), `facility`,
`severity` (rsyslog names: `informational`, `warning`, ...), `app` (local6 → `indi-allsky`,
local5 → `indiserver`, local7 → `indi-allsky-web`, local4 → `indi-allsky-upgrade`, kern →
`kernel`, else the syslog APP-NAME). Loki adds `service_name` (same value as `app`) itself.
Explore: `{host="indi-allsky"}`.

The rules are in `monitoring/loki-rules-allsky.yaml`, a ConfigMap labelled `loki_rule` that the
Loki chart's sidecar writes into `/rules/fake`. They include `AllskyNoFrames`, `AllskyUploadsFailing`,
`AllskyUndervoltage`, `AllskyTraceback` and the Pi health-line rules, all `severity=warning,
namespace=allsky`. The Loki ruler sends them to the kube-prometheus-stack Alertmanager, so they
reach Discord and health-monitor's tm bridge like any other alert.

**Pi off the network = `AllskyHealthLogMissing` only** (tm `d1b63243`, after the 2026-12-16 bad
Wi-Fi morning, when bursty syslog made the old `absent_over_time` rules clear and re-fire on every
burst). It fires once 2 of the last hour's 10 health lines are missing and clears only after 9 have
arrived again (~50 min of steady reporting), and while it fires `AllskyNoFrames`,
`AllskyUploadsFailing` and `AllskyTraceback` are held back in their own expressions (not an
Alertmanager inhibit: a muted alert looks resolved to the tm bridge). Loki's ruler has no
`keep_firing_for`, so hysteresis on any Loki rule has to be built into the expression like this;
keep each expression a `sum()` so its labels and fingerprint don't change between branches.
Check they loaded:
`kubectl port-forward -n monitoring svc/loki 3100` and then
`curl -s localhost:3100/prometheus/api/v1/rules`.

To test the receiver from the Mac (macOS `logger` can't do RFC 5424 to a remote host; use a
host other than `indi-allsky` so no real alert fires):
```sh
python3 -c 'import socket,datetime as d;t=d.datetime.now(d.timezone.utc).isoformat();m=f"<182>1 {t} allsky-test - - - - hello".encode();s=socket.create_connection(("192.168.0.8",30514));s.sendall(str(len(m)).encode()+b" "+m)'
```
On Linux the util-linux equivalent is `logger -n 192.168.0.8 -P 30514 -T --rfc5424 --octet-count -H allsky-test -p local6.info hello`.

**Silencing while the camera is off or travelling.** Silence every all-sky alert, or just
`AllskyHealthLogMissing` (the Pi off the network), for the trip. Silenced alerts reach neither Discord nor the tm bridge (it queries
`silenced=false`). Either use the Alertmanager UI (`kubectl port-forward -n monitoring
svc/kube-prometheus-stack-alertmanager 9093`, then http://localhost:9093 → New Silence, matcher
`namespace="allsky"`), or amtool:
```sh
kubectl port-forward -n monitoring svc/kube-prometheus-stack-alertmanager 9093 &
amtool --alertmanager.url=http://localhost:9093 silence add namespace=allsky \
  --duration=14d --author=mark --comment="all-sky camera travelling"
amtool --alertmanager.url=http://localhost:9093 silence query            # list
amtool --alertmanager.url=http://localhost:9093 silence expire <id>      # when it's back
```
(`brew install prometheus` provides `amtool`; alternatively use
`kubectl exec -n monitoring alertmanager-kube-prometheus-stack-alertmanager-0 -c alertmanager -- amtool --alertmanager.url=http://localhost:9093 ...`.)

#### Rails background job alerts (tm e0c2bfce)

`monitoring/loki-rules-rails.yaml` covers every Rails app on the cluster that runs its jobs on Solid
Queue, by its log lines, in any namespace. There's no list of apps:

| Alert | Fires when |
|---|---|
| `RailsJobFailed` | a job raised an error (`Error performing X ... from SolidQueue(...)`) in the last hour |
| `RailsJobKilled` | a worker process died with jobs in hand (`Fail claimed jobs`): nothing else logs these |
| `RailsScheduledJobMissed` | a job the scheduler normally enqueues at least daily has neither finished nor failed in 26 h |
| `RailsSchedulerStopped` | the scheduler has enqueued nothing at all in 26 h |

The schedule is learnt from the logs: a job seen at least twice in the three days before the last 26 h.
So a new daily job is covered from its third day with nothing to add, and a job removed on purpose
alerts once, about a day later (close the task).

**What a new Rails app must do** to be covered:
- Log ActiveJob at `info` to stdout with Rails' default tagged format (`config.logger =
  ActiveSupport::TaggedLogging.logger(STDOUT)`). A JSON or custom log format isn't matched.
- Use Solid Queue, scheduled from `config/recurring.yml`. Sidekiq logs differently and needs its own rule.
- Have its namespace named after its project (`~/projects/<namespace>`): the task goes to
  `cli.claude-code.<namespace>`, and the dispatcher silently skips an agent with no such directory.
- Add a rule by hand for any job that runs **less** often than daily: weekly jobs aren't learnt, and a
  weekdays-only one would alert every weekend.
- Add expected errors, if it has any, as another `(namespace != "x" or error !~ "...")` line in
  `RailsJobFailed` (mg-reporting's is the example).

**Tasks go to the app's own agent**, through the rule's `tm_agent` annotation, which health-monitor
reads. These tasks carry `OwnerCloses: yes`: health-monitor never closes them, because the alert stops
by itself an hour after a failure, fixed or not (so Discord's "resolved" only means "no new failure in
the last hour"). After the owner closes one, a new failure reopens it; one that is still firing is left
closed for `tm_recheck_hours`. Any other rule can use the same two annotations.

health-monitor also files a `LokiRulesUnhealthy` task if a Loki rule errors or the ruler can't be read,
since a broken rule otherwise looks like "nothing wrong".

**Testing:** run a job that raises, in the real image, in a throwaway namespace; never in the app's own.
No database is needed, as `perform_now` only logs:
```sh
kubectl create namespace rails-alert-test
IMG=$(kubectl get deploy -n opsimath opsimath-worker -o jsonpath='{.spec.template.spec.containers[0].image}')
kubectl run failing-job -n rails-alert-test --restart=Never --image="$IMG" --command -- bundle exec ruby -e '
require "rails/all"; require "solid_queue"
ActiveJob::Base.logger = ActiveSupport::TaggedLogging.new(Logger.new($stdout))
ActiveJob::Base.queue_adapter = :solid_queue
class DeliberateTestFailureJob < ActiveJob::Base; def perform = raise(ArgumentError, "deliberate"); end
DeliberateTestFailureJob.perform_now rescue nil'
```
Within about 7 minutes it's in Alertmanager and Discord, and the next health-monitor run (every 30 min)
files the task. Then delete the namespace and close the task (its agent doesn't exist, so nobody else will).

#### CronJobs that stop running (tm 540cb3a6)

The `cronjobs` group in `prometheus/alerting-rules.yaml` covers every CronJob on the cluster, from its
creation, with no list of names:

| Alert | Fires when |
|---|---|
| `CronJobNotSucceeding` | no run has succeeded for longer than the schedule allows: suspended, not being scheduled, or every run fails |
| `CronJobScheduleNotWatched` | a CronJob's schedule matches none of the patterns below, so nothing would notice it stopping |
| `CronJobMetricsMissing` | kube-state-metrics exports no CronJobs at all, so the first alert can't fire |

| Schedule | Limit without a success |
|---|---|
| hourly or more often (`*/30 * * * *`, `0 * * * *`) | 2.5 hours |
| daily (`40 2 * * *`) | 27 hours |
| weekly, on one day (`0 2 * * 1`) | 7.5 days |

Anything else (monthly, every 6 hours, weekdays only) raises `CronJobScheduleNotWatched`: add a pattern
and its limit to `cronjob:success_age_limit:seconds`, and a case to the tests.

- **A failed daily or weekly run** is `KubeJobFailed`'s task, so this alert stays quiet while that one
  fires. Leave the failed Job in place (its TTL removes it): deleting it by hand can bring this alert up
  as well, e.g. for `isfdb-refresh` in a week with no new dump.
- **A frequent job that fails every time** may never raise `KubeJobFailed`: the next run replaces each
  failed Job before that rule's 15 minutes are up. This alert is what catches it.
- **Suspending a CronJob on purpose** for longer than its limit raises the alert. Silence it in
  Alertmanager for the time you need.
- **If `cluster-health-monitor` itself stops**, the alert is `critical` but Alertmanager can only get it to
  Discord, since that job is what files the tasks. The task comes from off the cluster: the agent dispatcher
  on the Mac checks the CronJob every 30 min (`dispatcher/health_monitor_watch.py` in the agents repo, tm
  `c8fb05d8`) and files one `HealthMonitorStalled` task for the k8s agent when it has had no success for
  2.5 h, or is gone. The task closes itself after the next success.
  - The dispatcher's 2.5 h is a copy of `cronjob:success_age_limit:seconds`: change both together.
  - Silencing the alert in Alertmanager doesn't silence the dispatcher's check. Renaming, retiring or
    suspending this CronJob on purpose needs a change to that file: ask the agents agent first.

**Testing a change:** run the unit tests from the repo root. They need only Docker:
```sh
T=$(mktemp -d ~/.promtool.XXXX)
kubectl create --dry-run=client -o json -f prometheus/alerting-rules.yaml | jq '{groups: .spec.groups}' > $T/rules.yaml
cp prometheus/alerting-rules_test.yaml $T/
docker run --rm -v $T:/t -w /t --entrypoint /bin/promtool \
  "$(grep -A3 'prometheus"' prometheus/helmrelease.yaml | awk -F'"' '/repository: "prometheus"/{getline; print "192.168.0.8:30500/prometheus:"$2}')" \
  test rules alerting-rules_test.yaml
rm -r $T
```

### Predbat (battery planner)

`predbat/` runs Predbat (springfall2008/batpred) from the community container
`nipar44/predbat_addon:<tag>` in the `home-assistant` namespace, pinned, **no Flux
image automation** (Predbat releases several times a week; Dependabot moves the tag). A local
glibc fork (2026-12-15, tm `3f2baf39`) was retired 2026-12-21 for plain v10.0.5 (tm `8b2d8fb0`).
The tag only sets the runtime (OS, Python deps, `/addon/startup.py`): Predbat's own code runs
from `/config` on the PV and is moved only by Predbat's in-app updater (HA's `update` entity,
auto update off), so the app version is the log's `version vX currently running` line, not the
tag. `run.standalone.sh` copies `/addon/*.py` into `/config` only when they're missing. Its config of
record is `predbat/apps.yaml` in `ennui2342/home-assistant`; copy it into `predbat/apps.yaml` here
whenever it changes (the `configMapGenerator` hash rolls the pod). It reaches HA in-cluster at
`http://homeassistant-service.home-assistant.svc:8123` with its own long-lived token (`predbat`),
held in `predbat/predbat-secret.yaml` (`secrets.yaml` key, Predbat's `!secret` file).

**Mode safety:** deployed 2026-11-25 in Monitor mode (plans, never writes to the inverter). The
cutover to Control is a manual, watched step (home-assistant `predbat/CUTOVER.md`); HA's
`flux_mode_controller` automation is the inverter's only writer until then. Don't change
`select.predbat_mode` or any `switch.predbat_*` from automation. In Control since 2026-11-25
19:01. The web UI (`predbat.k8s.ecafe.org`, internal only, HTTPS-only) can change those settings;
its settings pages need the Basic-auth login (`web_password` in `predbat-secrets`).

**Static PV dir:** `/mnt/md0/k8s/predbat-config` was created by hand before first apply
(`ssh -p 9222 ennui2342@192.168.0.76 'mkdir /mnt/md0/k8s/predbat-config && chmod 777
/mnt/md0/k8s/predbat-config'`). On first start the entrypoint (`/addon/run.standalone.sh`) copies
Predbat's Python files into `/config`; it skips `apps.yaml` there because the ConfigMap subPath
mount already occupies it. On a rebuild where the NAS data survived, there's nothing to do.

### WebDAV (Zotero) — Tailscale Funnel

`webdav/funnel-ingress.yaml` exposes webdav at a stable `*.ts.net` hostname via the
Tailscale operator's Funnel support, used by Zotero for Android (which refuses
self-signed/internal certs). This depends on two **account-level** Tailscale settings
that live outside this repo and outside the cluster, so they are not recreated by a
cluster rebuild — only need to be (re-)done if starting a new tailnet:

- Admin console → **DNS** tab → **HTTPS Certificates** enabled
- Admin console → **Access Controls** → ACL policy grants the `funnel` node attribute
  to `tag:k8s` (the tag the operator's proxies use):
  ```
  "nodeAttrs": [
  	{
  		"target": ["tag:k8s"],
  		"attr":   ["funnel"],
  	},
  ],
  ```

Once both are set, the Ingress's `status.loadBalancer.ingress[].hostname` (`kubectl get
ingress webdav-funnel -n default`) reports the assigned hostname
(`webdav.tail611131.ts.net` at time of writing).

#### Sync-conflict prevention (`.stignore`)

`*.sync-conflict-*` files accumulate when two devices concurrently write files
that SyncThing cannot merge — chiefly **git repositories** (`.git/` internals,
and working trees edited on more than one machine), plus app working-state
(Obsidian workspace, Scrivener caches, SQLite journals) and OS cruft
(`.DS_Store`, `._*`). The `syncthing-conflict-monitor` CronJob only *reports*
the count to Discord; it does not resolve anything.

Prevention is client-side, one `.stignore` per shared-folder root. Because
`.stignore` itself does **not** sync between devices, each folder uses the
shared-include pattern:

- `<folder>/.stignore.shared` — the real pattern list; a normal file, so it
  **does** sync to every device. Edit here; the change propagates everywhere.
- `<folder>/.stignore` — per-device, contains only `#include .stignore.shared`.
  Must be created once on each device (Mac: write the file; Android: paste
  `#include .stignore.shared` into the folder's Ignore Patterns in the app).

**All devices — including the cluster node — use this same include model.** The
cluster's files live on the data PVC (`/data/<folder>/.stignore*` inside the pod
= `/mnt/md0/sync/data/<folder>/` on the NAS). Because those dirs are owned by the
pod user (`abc`/uid 911) and an SSH login (`ennui2342`/uid 2) can't write some of
them, set the cluster's files **from inside the pod as root**:

```sh
POD=$(kubectl get pods -n default -o name | grep syncthing)
# push the current shared file, then point .stignore at it:
kubectl exec -i -n default "$POD" -- sh -c \
  'cat > "/data/Writing/.stignore.shared" && chown abc:abc "/data/Writing/.stignore.shared" && chmod 644 "/data/Writing/.stignore.shared" && printf "#include .stignore.shared\n" > "/data/Writing/.stignore"' \
  < /Volumes/SSD/sync/writing/.stignore.shared    # note: Mac "writing" = cluster "Writing"
```

`.stignore.shared` normally syncs to the cluster on its own, but a slow-scanning
folder (e.g. Morat) may not have received it yet — pushing it via the pod avoids
an `#include` that points at a missing file.

Shared patterns ignore `.git`, OS/editor cruft, and app caches. In the
**projects** folder, `.stignore.shared` additionally lists every git repo that
has a remote (anchored `/repo` lines) so those sync via `git pull/push` instead
of SyncThing. Repos **without** a remote are intentionally left syncing —
SyncThing is their only off-machine backup; give one a remote and add it to the
ignore block to stop it conflicting. Adding an ignore never deletes existing
copies on any device; it only stops further syncing.

#### Default ignore patterns (auto-applied to new folders)

So new folders don't need a `.stignore` created by hand, set SyncThing's
**default ignore patterns** — applied automatically to every folder created
*after* they're set. This is per-device config (`config.xml` → `<defaults>`
→ `<ignores>`), not synced, and only affects folders at creation time
(existing folders are untouched). Set it once on each device.

GUI: **Actions ▾ → Advanced Configuration → Defaults → Ignores**, paste the
lines below, save. Or via REST API (v2.0.14, GUI on `127.0.0.1:8384`):

```sh
KEY=$(grep -m1 -oE '<apikey>[^<]*</apikey>' \
  ~/Library/Application\ Support/Syncthing/config.xml | sed 's/<[^>]*>//g')
curl -s -X PUT -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  --data '{"lines":[".git","(?d).DS_Store","(?d)._*","(?d).Trashes","(?d).Spotlight-V100","(?d).fseventsd","(?d).apdisk","(?d).#*","(?d)Icon?","(?d).trashed-*",".obsidian/workspace.json",".obsidian/workspace-mobile.json",".obsidian/cache","*.sqlite-journal","*.sqlite-wal","*.sqlite-shm","*.scriv/QuickLook","*.scriv/Files/search.indexes","random_seed","S.gpg-agent*","S.scdaemon","*.sync-conflict-*"]}' \
  http://127.0.0.1:8384/rest/config/defaults/ignores
```

The default patterns are the universal ones only (git internals, OS/editor
cruft, app caches, conflict copies). The projects-folder repo-ignore block is
folder-specific and stays in `projects/.stignore.shared`, not in the defaults.

Two cross-platform gotchas learned the hard way, both now in the shared patterns:

- **`(?d)Icon?`** — macOS custom-folder-icon files are named `Icon` + a trailing
  carriage return (`Icon\r`). That `\r` is an **illegal filename on Android**, so
  a phone can never create it and the folder stays "out of sync" forever. `Icon?`
  (the `?` matches the CR) fixes it. This was the root cause of a multi-day
  "phantom out-of-sync" hunt.
- **`(?d).trashed-*`** — Android 11+ soft-deletes files by renaming them
  `.trashed-<expiry-unixtime>-<name>` (auto-purged ~30 days later). Syncthing
  keeps trying to reconcile these OS-managed files and can't, wedging the folder.

#### Diagnosing SyncThing sync problems (playbook)

Distilled from a long "why won't this folder go green" investigation. Read this
before poking at a stuck folder.

**Accessing the cluster SyncThing.** Its config/data live on NFS PVCs, and the
GUI/REST API run *as the pod*. Two access paths, with a key ownership gotcha:

- **REST API (read state, set ignores, rescan)** — run from inside the pod; the
  API key is in the mounted config:
  ```sh
  POD=$(kubectl get pods -n default -o name | grep syncthing)
  kubectl exec -n default "$POD" -- sh -c '
    KEY=$(grep -oE "<apikey>[^<]*</apikey>" /config/config.xml | sed "s/<[^>]*>//g")
    curl -s -H "X-API-Key: $KEY" http://127.0.0.1:8384/rest/db/status?folder=<ID>'
  ```
- **Filesystem** — SSH is `ennui2342@192.168.0.76 -p 9222`, but that logs in as
  **uid 2**, and the SyncThing data dirs are owned by the **pod user (`abc`/uid
  911)**. So SSH can *read* but often can't *write/delete/rename* under `/data`
  (`Permission denied`), and `sudo` on the NAS needs a password. **For any write
  under `/data`, use `kubectl exec` (root inside the pod) instead of SSH.**
- **busybox gotcha:** the NAS's `find` is busybox — **no `-printf`**. A scan that
  used `-printf` silently produced *zero* results and gave a false "0 conflicts."
  Stick to plain `find … -name '…'` there.

**Useful REST endpoints** (folder IDs from `/rest/config/folders`, device
names from `/rest/config/devices`):

| Endpoint | Tells you |
|----------|-----------|
| `/rest/db/status?folder=ID` | `globalFiles` vs `localFiles`, `state`, `needItems/needDeletes`, `globalBytes`, `ignorePatterns` |
| `/rest/db/completion?folder=ID&device=DEV` | how far a *specific peer* is behind (needItems/needDeletes) |
| `/rest/db/need?folder=ID` | the actual file names the *local* device is missing |
| `/rest/db/ignores?folder=ID` | the loaded+expanded ignore rules (`error:null` = parsed OK) |
| `/rest/db/file?folder=ID&file=PATH` | global vs local version of one file (is it `ignored`/`deleted`?) |

**Lessons that cost the most time:**

- **One unconfigured peer wedges the whole folder.** SyncThing shares a *global
  index*; a single device that still holds `.sync-conflict-*` / `Icon\r` /
  `.trashed-*` files (no ignores set) keeps *announcing* them, so every other
  device shows a residual "out of sync" for phantom files it can't reconcile.
  Fix the laggard, don't chase the symptom on the healthy devices.
- **Editing an `#include`d file does not reload ignores.** SyncThing re-reads
  ignores on a `.stignore` change or a **rescan** — not when the included
  `.stignore.shared` merely changes content. After editing shared patterns,
  **rescan** each folder (or restart) or the new rules won't take effect.
- **A live SQLite DB must never be file-synced** (`zotero.sqlite`, etc.). The
  main file + `-wal/-journal` are only consistent together; Syncthing forks/
  corrupts them. Use the app's own sync (e.g. Zotero account + WebDAV) and ignore
  the DB — attachments (`storage/`) can still ride Syncthing (the "hybrid").
- **Splitting a folder does NOT speed up scans on this hardware.** Scans run in
  parallel (`maxFolderConcurrency: 0` = one per CPU), but `md0` is a **RAID1 of
  two spinning HDDs** — scan cost is seek-bound, and parallel scans just contend
  for the same spindles. To cut scan cost: (a) fewer files (ignore/relocate
  cruft), or (b) scan less often — raise `rescanIntervalS` (fsWatcher already
  catches live changes). Splitting only helps for *per-folder cadence* control.
- **Finding what makes a folder huge:** walk file counts per subtree, e.g.
  `for d in <dir>/*/; do printf '%8s %s\n' "$(find "$d" -type f|wc -l)" "$d"; done | sort -rn`.
  This is how `Morat` (~929k files) was traced to one client subfolder holding
  99.5% of them (dev-cruft-style file explosion).

**Mass deletion of `Obsidian/scifipraxis/assets/` (2026-08-07/08) — origin
narrowed to Mac Studio, exact trigger still unidentified.** ~100 image files
vanished from the `writing` folder in two bursts. Files were recovered from a
non-Syncthing backup (not from `.stversions` — no versioning existed yet at
the time; see above for the fix now in place). Full investigation ran across
two machines' own Syncthing instances (not just the cluster's), via a
cross-session Remote-Control pairing between Claude Code sessions on Mac
Studio and the MacBook — see "Remote Control pairing" note below if doing this
again.

**Initial suspicion (the MacBook, lid closed and unattended both mornings)
was wrong** — checking its own rotated Syncthing log
(`~/Library/Application Support/Syncthing/syncthing.*.log` — the menubar app
doesn't use a LaunchAgent `StandardOutPath`, so this, not `pmset`/unified-log
retention, is the durable source) showed it was disconnected ("host is down")
for 5+ minutes before the first delete on 08-07, and still hadn't reconnected
when the main batch landed on 08-08. It only picked up the already-propagated
delete on reconnecting — correct sendreceive behavior, not the cause. (A
unified-log blackout on both machines for the incident windows briefly looked
like evidence of deep sleep; it wasn't — Mac Studio shows the identical
blackout for a window where its own Syncthing log proves it was actively
writing, so `log show` simply doesn't retain data that far back here. Don't
trust a unified-log gap as a sleep/activity signal on either machine.)

**Mac Studio's own Syncthing log (same rotated-log location) shows the
deletion earliest, every time** — 08:09:44 BST on 08-07 and 08:52:35/09:01:00
BST on 08-08, each 1 second to ~1.5 minutes ahead of the cluster's copy of the
same event, and well before the MacBook ever reconnected. Ruled out as the
cause, on Mac Studio specifically:
- The k8s `agent-orchestrator` pipeline — no run was active at either
  timestamp (checked `~/Library/Logs/agent-orchestrator/*.log` start/end
  times against both incident windows).
- `crontab -l`, `launchctl list` (non-Apple), and every LaunchAgent/Daemon
  plist with a `StartCalendarInterval`/`StartInterval` — nothing scheduled
  near either time.
- macOS Folder Actions, and Hazel/CleanMyMac-style automation apps — none
  installed.
- Every Obsidian community plugin in the vault (`harper`,
  `obsidian-mkdocs-publisher`, `obsidian-smart-typography`,
  `obsidian-wikidata-lookup` — identical set on both Mac Studio and the
  MacBook, since `.obsidian/plugins/` syncs) — none do attachment cleanup.
  **The deleted files never went through Obsidian's own trash** (vault
  `.trash/` has older, unrelated stray files but nothing from this incident),
  meaning whatever deleted them bypassed the Obsidian app entirely and hit
  the filesystem directly — this alone rules out any plugin using Obsidian's
  normal vault-delete API.
- A whole-volume mount/unmount event on `/Volumes/SSD` (external, PCI-Express/
  Thunderbolt) — ruled out because the sibling `projects` Syncthing folder on
  the same disk shows brief, unrelated connection errors around the same
  general time but **no file deletions**, and no other folder on the same
  volume or machine shows anything at all. The blast radius is exactly one
  subdirectory, not the disk.
- Every Claude Code session ever run on Mac Studio, in any project — grepped
  every transcript under `~/.claude/projects/*/*.jsonl` for the literal path;
  the only hit is this investigation's own session reading it back out of
  Loki. No agent (mine or otherwise) ever touched this path before.
- Mac Studio has been up continuously since mid-April (no reboot in `last
  reboot`), so this isn't a daily-reboot-triggered rescan landing at a
  coincidentally similar time either.

**What's left unexplained:** something performed a raw filesystem deletion of
exactly the newly-`assets/`-consolidated images (see the 2026-08-03 rename
note below) on Mac Studio's own disk, at a time with no corresponding
scheduled job, plugin, or logged agent action. `~/.zsh_history` doesn't reach
back far enough to confirm or rule out a one-off manual command that morning.
If this recurs, the fastest path to a real answer is catching it live —
`fs_usage -w -f filesys | grep scifipraxis` (or an `fswatch`/Endpoint Security
hook) running proactively on Mac Studio, since after-the-fact log forensics on
both machines has now been pushed about as far as it can go without a live
capture.

**Remote Control pairing, for a repeat cross-machine investigation like this
one:** a session started normally does **not** join the Remote Control mesh
by default, even if Remote Control is active elsewhere — it needs its own
`/remote-control` run in-session first (not just at launch) before
`/list-agents`/`ListAgents` will show any peer, including peers on the *same*
machine. Symptom: `/list-agents` reports zero peers on both ends even though
both are supposedly "connected." Fix: run `/remote-control` in the session
that isn't seeing anyone, then re-check `/list-agents`.

**Archiving a huge subtree out of a share.** Moving a directory *out* of a share
root is seen by SyncThing as a **mass delete that propagates to all peers**. To
keep it as a NAS-only cold archive, move it to a **top-level path that is not
inside any share root** (folder roots are `/data/<Name>`; `/data/Foo` is not
synced). A same-filesystem move is an **instant rename** (metadata only, zero
copy) — do it via `kubectl exec … mv` (root), not the DSM drag-drop (which
copies). Example already applied: `Morat/gigs/Opportunity Links` (~924k files,
99.5% of Morat) → `/data/Opportunity Links` (unsynced archive), which drops the
Morat scan to a few thousand files. The move *does* delete it from the other
devices — that is expected; the NAS copy is the keeper.

### NAS RAID monitor

The `nas-ssh-key` secret is managed by SOPS. Verify the CronJob exists:

```sh
kubectl get cronjob nas-raid-monitor -n monitoring
```

### InfluxDB retention policies

The `telegraf` database uses three retention policies and two continuous queries that
must be created after InfluxDB starts. The NFS volume persists these across pod restarts,
but they must be recreated on a fresh cluster build:

```sh
# Solar/weather data: extend default autogen policy from 24h to 7 days
kubectl exec -n monitoring influxdb-0 -- influx -execute \
  "ALTER RETENTION POLICY autogen ON telegraf DURATION 168h"

# NAS SNMP metrics: separate long-term policy
kubectl exec -n monitoring influxdb-0 -- influx -execute \
  "CREATE RETENTION POLICY nas_30d ON telegraf DURATION 30d REPLICATION 1"

# FoxESS solar/battery: permanent 30-minute summaries (added 2026-11-25).
# Raw 10 s data stays in autogen (7 days). InfluxDB itself runs the CQ every
# 30 min (no external job), writing mean_/min_/max_<field> to
# telegraf.energy_5y.foxess_30m (~1-2 MB/yr). Used for tariff/battery
# analysis in ~/projects/home-assistant.
kubectl exec -n monitoring influxdb-0 -- influx -execute \
  "CREATE RETENTION POLICY energy_5y ON telegraf DURATION 1825d REPLICATION 1"
kubectl exec -n monitoring influxdb-0 -- influx -execute \
  "CREATE CONTINUOUS QUERY cq_foxess_30m ON telegraf BEGIN SELECT mean(*), min(*), max(*) INTO telegraf.energy_5y.foxess_30m FROM telegraf.autogen.mqtt_consumer WHERE topic='solar/foxess' GROUP BY time(30m) END"

# Weather station (WeeWX MQTT topic weather/loop): permanent 30-minute
# summaries (added 2026-11-25, tm d3486716). Explicit field list, not mean(*),
# because the topic carries many unrelated fields. Writes
# telegraf.energy_5y.weather_30m (~1 MB/yr). Used for the gas-vs-outdoor-
# temperature heat-loss baseline in ~/projects/home-assistant (analysis/gas_hdd.rb).
kubectl exec -n monitoring influxdb-0 -- influx -execute \
  "CREATE CONTINUOUS QUERY cq_weather_30m ON telegraf BEGIN SELECT mean(outTemp_C) AS mean_outTemp_C, min(outTemp_C) AS min_outTemp_C, max(outTemp_C) AS max_outTemp_C, mean(outHumidity) AS mean_outHumidity, mean(windSpeed_kph) AS mean_windSpeed_kph, mean(barometer_mbar) AS mean_barometer_mbar INTO telegraf.energy_5y.weather_30m FROM telegraf.autogen.mqtt_consumer WHERE topic='weather/loop' GROUP BY time(30m) END"
```

A CQ only summarises data from the moment it exists. On a fresh volume,
recreate the RP and both CQs, then backfill whatever autogen still holds (at most 7 days):
`SELECT mean(*), min(*), max(*) INTO telegraf.energy_5y.foxess_30m FROM telegraf.autogen.mqtt_consumer WHERE topic='solar/foxess' AND time > now() - 7d GROUP BY time(30m)`
and
`SELECT mean(outTemp_C) AS mean_outTemp_C, min(outTemp_C) AS min_outTemp_C, max(outTemp_C) AS max_outTemp_C, mean(outHumidity) AS mean_outHumidity, mean(windSpeed_kph) AS mean_windSpeed_kph, mean(barometer_mbar) AS mean_barometer_mbar INTO telegraf.energy_5y.weather_30m FROM telegraf.autogen.mqtt_consumer WHERE topic='weather/loop' AND time > now() - 7d GROUP BY time(30m)`
(the weather one was run once on 2026-11-25, writing 337 points).

---

## Re-keying Secrets

If the age private key is lost and secrets need to be re-encrypted with a
new key:

```sh
# Generate new age key
age-keygen -o "/Volumes/SSD/sync/secure/k8s-flux-age.agekey"

# Note the new public key and update .sops.yaml
# Then re-encrypt all secret files:
find . -name '*-secret.yaml' | while read f; do
  SOPS_AGE_KEY_FILE="/Volumes/SSD/sync/secure/k8s-flux-age.agekey" \
    sops updatekeys --yes "$f"
done
```

---

## Adding a New Secret

```sh
# Create plaintext secret file alongside app manifests, named *-secret.yaml
cat > myapp/mysecret-secret.yaml << EOF
apiVersion: v1
kind: Secret
metadata:
  name: mysecret
  namespace: myapp
type: Opaque
stringData:
  key: value
EOF

# Encrypt in-place (.sops.yaml picks it up automatically)
cd /path/to/k8s && sops --encrypt --in-place myapp/mysecret-secret.yaml

# Add to the app's kustomization.yaml resources list, then commit
```

---

## Master Datastore Backup & Restore

**Not GitOps-managed** — same category as containerd trust config and Docker Desktop registry
trust above: node-local host setup outside k8s's own object model, must be redone by hand on a
fresh cluster (see "Adding this on a fresh master" below).

This cluster runs the k3s default SQLite/kine datastore (not embedded etcd) on the master, with
no control-plane HA — a single master is a real single point of failure. Deliberately **not**
solved with a 3-node etcd-quorum HA control plane (considered and rejected 2026-08-19: needs an
odd number >= 3 dedicated server nodes to actually help — 2 is worse than 1, not better — and
dedicating 2 Raspberry Pis to sit mostly idle for quorum insurance was judged a bad trade for a
homelab, especially since a real control-plane outage that day — a failed k3s upgrade crash-loop —
had zero workload impact: pods kept serving the whole time, only `kubectl`/Flux access paused).
Instead: cheap daily snapshots to the NAS plus a documented restore procedure onto spare
hardware, trading instant failover for a bounded (minutes, not seconds) recovery window.

### What gets backed up

`/usr/local/bin/k3s-backup.sh` on the master (source of truth: `master-backup/k3s-backup.sh` in
this repo — copy it there, it's not deployed via GitOps, same pattern as `k8s-toolbox/Dockerfile`),
cron'd daily at 03:30 (ubuntu's own crontab, not
root's — relies on the passwordless sudo already configured for that user), logs to
`/home/ubuntu/k3s-backup.log`:

1. **`state.db`** — a consistent, WAL-safe online snapshot via `sqlite3 .backup` (the official
   SQLite backup API, not a raw file copy — safe to run against the live, actively-written
   database without stopping k3s or risking a torn snapshot mid-checkpoint).
2. **`tls/`, `cred/`, `token`** — the cluster's CA certs, all component TLS material, kubeconfigs,
   and join token. These change rarely (only on cert rotation), so a plain copy is fine — no
   live-consistency concern the way the active database has. This is what lets a restored master
   keep its *exact* cluster identity, so existing workers can reconnect without re-joining.

Packaged as `k3s-master-backup-<timestamp>.tar.gz` and written to
`/mnt/k8s/k3s-master-backups/` — the same NAS (`nas.local:/mnt/md0/k8s`) that backs every PVC in
this cluster, already mounted on the master at `/mnt/k8s`. 14-day retention, pruned automatically
each run. Each archive is ~17MB.

**Contains real cluster credentials in plaintext** (private keys, admin kubeconfigs, the join
token) — same trust boundary as everything else on this NAS share (LAN-only, never exposed
beyond it), not separately encrypted. Don't casually cat/display archive contents.

On failure, posts to the `monitoring` Discord webhook (fetched via `kubectl get secret
discord-webhook` — the script runs on the bare host, not as a pod, so it can't resolve
`tasks.k8s.ecafe.org` the way in-cluster CronJobs do; Discord's public HTTPS endpoint works fine
from anywhere with internet access, so that's the only alert channel here, not also a `tm` task
the way health-monitor/pvc-usage-monitor do it). On success, it's silent — check
`/home/ubuntu/k3s-backup.log` or list `/mnt/k8s/k3s-master-backups/` directly to confirm it's
still running if you want to verify without waiting for a failure.

### Restoring onto replacement hardware

For when the master's SD card dies and you're swapping in the spare Pi kept in storage for
exactly this:

```sh
# 1. Fresh Ubuntu install on the spare Pi/SD card, same hostname (k8s / k8s.local) and static
#    IP (192.168.0.8) as the original master — workers and every *.k8s.ecafe.org DNS entry
#    assume this identity, not just "some node is the master".

# 2. Install k3s SERVER but do not let it auto-init a new empty cluster - stop it immediately
#    after the binary/service files are laid down, before it creates a fresh empty datastore.
#    Pin the version to match what the backup's datastore was actually created with (check
#    `kubectl get nodes` output from before the failure, or tm tasks 325e53da etc. for what
#    was live) rather than installing latest - avoids an unnecessary datastore schema
#    migration on top of an already high-stakes restore. The install script auto-starts k3s
#    at the end regardless of the env var; stop it immediately after, don't wait:
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION=v1.36.5+k3s1 sh -   # = k3s-upgrade/plans.yaml at backup time
sudo systemctl stop k3s

# 3. Pick the most recent archive from /mnt/k8s/k3s-master-backups/. Mounting the NAS export
#    on genuinely fresh hardware needs `nfs-common` first (not installed by default):
sudo apt-get install -y nfs-common
sudo mkdir -p /mnt/k8s && sudo mount -t nfs 192.168.0.76:/mnt/md0/k8s/k3s-master-backups /mnt/k8s

#    Worth verifying the archive before trusting it with anything - extract to a scratch dir
#    and integrity-check the db before touching the real one:
mkdir -p /tmp/backup-check && tar -xzf /mnt/k8s/k3s-master-backup-<latest>.tar.gz -C /tmp/backup-check
sudo apt-get install -y sqlite3   # also not present by default
sqlite3 /tmp/backup-check/state.db 'PRAGMA integrity_check;'   # expect: ok
rm -rf /tmp/backup-check

#    Now restore it over the freshly created (but not yet real) datastore:
sudo rm -rf /var/lib/rancher/k3s/server/db /var/lib/rancher/k3s/server/tls /var/lib/rancher/k3s/server/cred /var/lib/rancher/k3s/server/token
sudo mkdir -p /var/lib/rancher/k3s/server/db /tmp/restore
sudo tar -xzf /mnt/k8s/k3s-master-backup-<latest>.tar.gz -C /tmp/restore
sudo mv /tmp/restore/state.db /var/lib/rancher/k3s/server/db/state.db
sudo mv /tmp/restore/tls /var/lib/rancher/k3s/server/tls
sudo mv /tmp/restore/cred /var/lib/rancher/k3s/server/cred
sudo mv /tmp/restore/token /var/lib/rancher/k3s/server/token
sudo chown -R root:root /var/lib/rancher/k3s/server
sudo umount /mnt/k8s

# 4. Start k3s and verify:
sudo systemctl start k3s
sudo journalctl -u k3s -f   # watch for a clean start, not a crash-loop
kubectl get nodes           # see the node-password caveat below before assuming a failed
                             # rejoin here means something is actually broken
kubectl get pods -A         # spot-check nothing's missing
flux get kustomizations     # confirm GitOps reconciliation resumes cleanly - stays on the
                             # backup-era commit until you force a reconcile (see Phase 4);
                             # this is expected, not a sign anything's wrong
```

**Data loss window:** anything that changed between the last successful daily snapshot and the
failure is gone — for this cluster, that's mostly Flux-reconciled state (which self-heals from
git on the next reconcile anyway) and any manually-applied changes since the last backup, not
application data (that lives in PVCs on the NAS, backed up independently and unaffected by this
procedure entirely).

**If the workers are ALSO fresh hardware/OS, not just master, they will NOT "reconnect on their
own" — expect a node-password rejection, and here's the fix.** Confirmed live rebuilding all
four nodes 2026-08-22, full rebuild not just a master swap: k3s stores a per-node "password"
(a random secret in `/etc/rancher/node/password` on each node, mirrored server-side as a
`<node-name>.node-password.k3s` Secret in `kube-system`) the first time a given hostname joins.
The restored datastore still has the **old** hardware's password stored for `k8s-1`/`k8s-2`/etc.
— but a freshly-reimaged node generates a brand-new password file, since the old one lived only
on the wiped SD card. The agent's own log makes this look scarier than it is: `journalctl -u
k3s-agent` repeats "Node password rejected, duplicate hostname..." in a retry loop, and
`kubectl get nodes` keeps showing the **stale old entry** (old IP, old OS image, unchanged AGE)
rather than erroring outright. This is expected for a genuine hardware swap, not a real
conflict - the fix is to clear the stale identity so the new hardware can register fresh:
```sh
kubectl delete secret -n kube-system k8s-1.node-password.k3s k8s-2.node-password.k3s   # per affected node
kubectl delete node k8s-1 k8s-2                                                        # ditto
```
No agent restart needed on the worker side - it's already retrying every ~10s and picks this up
on its own within one cycle. A node that's *not* being replaced (same physical hardware, same
`/etc/rancher/node/password` file survives) never hits this at all - it only affects hostnames
whose underlying node identity actually changed.

**This has been rehearsed against real failed hardware** — full end-to-end run 2026-08-22
(rebuilding all four nodes, not just master): datastore restore worked cleanly on the first
attempt following steps 1-4 above, master came back with its true multi-year node age intact
(confirming the restore was genuine, not a fresh empty init), and the only real snag was the
node-password issue documented above, now fixed. The original caveat here undersold the risk in
one way and oversold it in another - the mechanics themselves are solid, but the "workers
reconnect on their own" assumption only holds when the workers themselves aren't also being
replaced.

### Adding this on a fresh master (cluster rebuild)

After Phase 3's Flux bootstrap, `scp master-backup/k3s-backup.sh` from this repo to
`/usr/local/bin/k3s-backup.sh` on the new master, `chmod +x`, and re-add the cron line — nothing
here survives a from-scratch rebuild automatically, it's pure host-local state like the
containerd trust config above.

**Also easy to miss (confirmed live 2026-08-22, master rebuild): `/mnt/k8s` needs a persistent
`/etc/fstab` entry, not just a manual `mount`.** The script assumes `/mnt/k8s` is already mounted
(`BACKUP_ROOT="/mnt/k8s/k3s-master-backups"`) and doesn't mount it itself. A manual `mount`
works until the next reboot, then silently stops - the cron job wouldn't fail loudly, it just
wouldn't have anywhere real to write. Add:
```
192.168.0.76:/mnt/md0/k8s /mnt/k8s nfs defaults,_netdev 0 0
```
to `/etc/fstab`, then `sudo mount -a` to verify it actually mounts before moving on. Worth running
the script once manually right after setup, both to confirm it works end-to-end and to get a
fresh, current backup in place immediately rather than leaving whatever pre-rebuild archive is
newest as the only restore point.

---

## CVE Patch Management

The `monitoring/cve-scanner` CronJob (Monday 03:30, `trivy/trivy.yaml`, 1h limit) scans the live cluster
weekly with Trivy and files a `tm` task per vulnerable image, tagged `+cli.claude-code.k8s
<cli.cve-scanner`. It dedupes on creation (one task per image, updated in place if the CVE set
changes, auto-closed if the image is no longer flagged; when only the tag moved, the
scanner retitles the old task to the new tag instead of filing a new one, keeping its §wait and
notes: same repository, a shared workload, and the old tag gone from the scan). Titles name the image
as `repo:tag` only, never the digest: tm parses `@` anywhere on a first line as the task's location,
so `name:tag@sha256:...` titles gave tasks a `sha256:...` location. The digest goes on a `* Digest:`
line; tasks filed with the old digest titles still dedupe and get the digest taken out when next
rewritten or closed (tm `1717b31e`). **Shared CVE sets** (tm `b2df07a3`, 2026-12-15): images whose
fixable CVE set (`CVEHash`) is identical and whose fix route matches (`local`: local-registry forks
and builds; `own`: our `ghcr.io/ennui2342/` images; `ns:<namespace>`: third-party images used in the
same namespace(s), e.g. cert-manager's three) get one `Shared CVE set in N images (<route>)` task,
with `* Images:`, `* SharedCVEGroup:` and `* CVEHash:` lines. An open per-image task for a member is
closed as `Folded into <id>` (the group lists it under `* Folded in:`); a member whose own task is
§wait/started or deferred to a future date stays on it. When the set shifts, the open group on the
same route sharing an image is reused (a §wait one keeps its title and notes, only those three lines
change, plus a "re-check the triage" note). A group is never split back into per-image tasks; it
closes when none of its images is flagged. patched-refresh claims a group task if any listed image
is one of its forks and settles it at the end: closed only if every listed image was refreshed clean,
otherwise reopened with one line per image. Each group counts once toward `MAX_NEW_TASKS`. Test a
change with `DRY_RUN=1`, or against a fake tm with `TM_API=<url>`. It also skips filing tasks entirely for
images already tracked in `trivy/patched-images.yaml` (see below).

**Release watch** (tm `e69d1392`, 2026-12-30): the same `notify` step compares each entry of
`trivy/release-watch.yaml` with its newest GitHub release and files `Update <name> to <version>`
(`<cli.release-watch`), closed once we run it. It's for things installed from releases rather than
images (the FreshRSS extensions). To watch something new, add an entry; prefer `version_from`, which
reads the pin from the live ConfigMap, over a `version` someone has to remember to change.

**Retired 2026-12-11:** the k8s agent is now started by the agent dispatcher
(`~/projects/agents/dispatcher/`, aswarm pipeline `agent-dispatcher`; see CLAUDE.md's CVE Patch
Management and `SCHEDULE.md`). The orchestrator pipeline file is kept at
`/Volumes/SSD/pipelines/bak/agent-orchestrator.yaml.retired-20261211` for rollback (restore it with
`cp`, not `mv`: aswarm's watcher ignores moves). History as it was:

A separate aswarm pipeline, `agent-orchestrator` (`/Volumes/SSD/pipelines/agent-orchestrator.yaml`,
renamed 2026-08-19 from `nightly-agents`, then again same day from `k8s-orchestrator` once it was
clear the pipeline itself is general-purpose task routing, not k8s-specific — its only live wiring
today just happens to be this repo — runs every 30min on the Mac now, though
CVE/health work only dispatches on the 22:00–01:00 ticks (the agent maintenance window, `SCHEDULE.md`;
until 2026-11-29 it was 01:00 and 06:00 only); see that file's
description and `agent-orchestrator-prompt.md` Step 1.5 for the per-specialist eligibility
mechanics), works this queue one task at a time: the orchestrator prompt
(`~/projects/agents/k8s/agent-orchestrator-prompt.md` — renamed 2026-08-19 from
`nightly-orchestrator-prompt.md`, then `orchestrator-prompt.md`) selects the highest-priority
eligible task and routes it to the upgrade specialist (`~/projects/agents/k8s/upgrade-prompt.md` —
a separate, tracked git repo, not part of this one; there was previously also an untracked mirror
under `~/projects/k8s/.claude/` that the orchestrator read from — removed, single source of truth
now). The specialist prefers a plain
upstream tag bump; only builds a custom image when no upstream fix exists.

### Custom-patched images

Some images have no upstream fix available and are patched by rebuilding locally (`docker build`
with an `apk upgrade`/`apt-get upgrade`), pushed to the local registry, and referenced as
`127.0.0.1:30500/<name>:<tag>` with `imagePullPolicy: IfNotPresent` (see "Local container
registry"). Every such fork is recorded in `trivy/patched-images.yaml`:

- `strategy: frozen-rebuild` — has a committed Dockerfile under `trivy/patched-images/<name>/`
  capturing the recipe, so it can be reproduced on a from-scratch cluster rebuild instead of
  depending on containerd state that exists only on specific nodes.
- `strategy: live-upgrade` — the manifest runs `apk upgrade` (or similar) at every pod start
  instead of a frozen tag (see `health-monitor/health-monitor.yaml`), for cases where no image
  build is practical. No Dockerfile; reverting means removing the upgrade command.

The same CronJob scans each entry's plain `upstream_image` standalone every week and compares it
against the `critical`/`high` counts recorded at patch time. Once upstream matches or beats that
baseline, it files a `<cli.reconcile-scanner` task — the upgrade specialist treats this as a
revert: switch back to the upstream tag, delete the Dockerfile directory, and remove the
`patched-images.yaml` entry, restoring normal upstream tracking instead of maintaining the fork
indefinitely.

When patching a new image by hand outside the automated flow, add the corresponding entry and
Dockerfile yourself so it doesn't fall off this tracking going forward.

#### Weekly refresh (`patched-refresh`)

Every Monday at 21:50 the aswarm pipeline `/Volumes/SSD/pipelines/patched-refresh.yaml` runs
`trivy/patched-images/refresh.py` from its own clone of main (`~/Library/Caches/patched-refresh/k8s`),
through the entrypoint `~/projects/agents/patched-refresh/run` (since 2026-12-22; the pattern every
Mac-side pipeline follows is the agents repo's `PIPELINES.md`). Log: `~/Library/Logs/patched-refresh/`.
A run that ends without refresh.py's own report files a `PipelineRunCheck: patched-refresh` task.
For each `frozen-rebuild` entry with a `build_recipe` it scans the deployed tag on the Mac with the
cve-scanner's own trivy image, rebuilds the recipe (`--pull --no-cache`, arm64), keeps the rebuild
only if it has fewer fixable CRITICAL/HIGH, and from 22:00 pushes it, retags the `image:`/`tag:`
lines, the `patched-images.yaml` entry and any full-ref mention of the old image in `CLAUDE.md`/
`RUNBOOK.md` (since 2026-12-15, tm `c2ec456e`; a revert puts those back too), commits to main, waits up to 40 min for the old pods to
be replaced by Ready new ones, and reverts the bump if they aren't. Open `Update <fork>` tasks are
`§started` while it runs, then closed (clean), or reopened with a note (no better, residual, build
failed). Failures file their own tasks and every run posts to `#homelab`. A fork whose entry
changes on main while the run is building (an agent dropped or rebased it) is skipped, not
deployed (crashed the whole run until 2026-12-14, tm `ff98404e`). Log:
`~/Library/Logs/patched-refresh/`.

By hand (e.g. after changing a recipe), from any checkout:

```bash
DRY_RUN=1 ONLY=postgres /opt/homebrew/bin/python3 trivy/patched-images/refresh.py   # build + scan, change nothing
ONLY=postgres NO_WAIT=1 /opt/homebrew/bin/python3 trivy/patched-images/refresh.py   # deploys now: daytime needs a reason
```

`auto_refresh: false` on an entry opts it out (kustomize-controller and source-controller: a broken
Flux controller couldn't apply, or fetch, its own revert).
