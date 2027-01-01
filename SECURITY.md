# Security: how the homelab is kept patched

This is the one place that explains how everything on the network gets security fixes: who or
what updates each piece, how fixes reach production, what watches for gaps, and what isn't
covered yet. Read it before changing how anything is updated or deployed, before adding an app,
and when triaging a CVE task. Written 2026-11-29, from a survey that found most of this was
not true yet (see "History"). Keep it current: when an update route changes, change it here.

`CLAUDE.md` has the cluster facts; `LINT.md` has the checkable rules this implies;
`RUNBOOK.md` has procedures. This file is the policy and the map.

**Who keeps it true:** the deploy and upgrade specialists update it in the same commit as any
change to how an image gets updated ("Keep the records current" in their prompts), and the
fortnightly fleet audit checks it against reality every run (its "Phase 1b": Dependabot on every
image-building repo, the Exceptions and gaps tables against their tasks, `.github/dependabot.yml`
against what's written here).

## Principles

1. **Automatic by default.** A fix that waits for a human to have time doesn't get applied.
   Every component has an automated route from "fix released" to "fix running". Manual steps
   are allowed only with a written reason (in `CLAUDE.md`'s entry for that app and in the
   exceptions table below) and a tracked task for the route forward.
2. **One owner per update.** Each thing that can be updated (a library, a base image, an image
   tag in a manifest, a chart version) has exactly one tool responsible for bumping it. Two
   tools on the same line fight; no tool on a line means it never moves.
3. **Patching is not upgrading.** A security fix almost never needs a new version of the app:
   rebuild the same app version with current libraries and base image. Patch rebuilds should be
   frequent and fully automatic; app upgrades can be paced, soaked and, where something is
   coupled, coordinated.
4. **Pace, don't block.** For things that release too often or are risky (Predbat), use a
   cadence (weekly), a cooldown (only take releases a week old) and safe hours, not a human
   gate. Majors are the only routine human decision.
5. **A coupled system gets one version pin that every side follows automatically**, never
   "a human keeps two things in step". In practice the human never does, and both sides rot.
6. **The deploy gate is automated checks, not a person watching**: CI on the merge, Flux health
   checks on the rollout, and alerts that become tm tasks.
7. **The scanner audits, it doesn't fix.** Trivy finds what slipped through every owner below
   and files a task. **Not scanned is not clean**: a scan that can't read an image says so.
8. **Every gap ends in a tm task**, the same rule as alerting (`CLAUDE.md`, "Monitoring &
   Alerting").

## Layers at a glance

| Layer | Updated by | Watched by |
|---|---|---|
| Node OS packages (Ubuntu 26.04, 4 nodes) | `unattended-upgrades`; reboots by `k8s-gated-reboot.timer` in the 05:10–05:55 window, only if the cluster is healthy (`node-provisioning/`) | `NodeRebootHeld` alert; `os-eol-scanner` (weekly, LTS end-of-life) |
| k3s and its bundled images (`rancher/*`: Traefik, CoreDNS, local-path, metrics-server, klipper-helm) | `k3s-upgrade/plans.yaml` via system-upgrade-controller, **human-scheduled**, one minor at a time (RUNBOOK, "Upgrading k3s") | cve-scanner folds their CVEs into the single `#~k3s-upgrade` task |
| Helm charts (kube-prometheus-stack, cert-manager, Loki, ...) | Flux, within each HelmRelease's pinned semver range; moving a range is a human decision | cve-scanner (the images they run) |
| Our own app images (`ghcr.io/ennui2342/*`) | Contents: the app repo's Dependabot. Tag in manifests: Flux image automation | cve-scanner, after a 14-day grace for library CVEs |
| Third-party images, plain upstream tags | This repo's Dependabot (`.github/dependabot.yml`), being rolled out app by app; the rest still by hand | cve-scanner |
| Third-party images we forked (`127.0.0.1:30500/*-patched`) | The reconcile scanner (`trivy/patched-images.yaml`) + whoever rebuilds the fork | cve-scanner |
| Devices off the cluster (Pis, NAS, Mac containers, cameras, microcontrollers) | **Nothing yet** | **Nothing yet** (tm `3b13afca`) |

## Who updates what

The one-owner rule, per image line in this repo's manifests and per file in the app repos:

| What changes | Where it lives | Owner | Never touched by |
|---|---|---|---|
| Libraries and base image inside our own images | App repo: `Gemfile.lock`, `requirements*.txt`, `uv.lock`, `package-lock.json`, `Dockerfile` `FROM`, Actions | **App repo's Dependabot** (every app repo since 2026-12-01: alerts, security updates, weekly version updates Tue 11:00 UK). Patch/minor merge themselves once the `test` check on the PR passes, in every repo via the same weekday 10:00–15:00 UK sweep with the built-in token, which then starts the build (2026-12-01; opsimath's earlier GitHub-auto-merge-with-a-token setup was replaced the same day). **Only Dependabot auto-merges:** a PR one project opens on another goes to the owning project's agent to review and merge **Majors are announced in #homelab when their PR opens** and never merge themselves. The lock file must be what the image installs, or the alerts describe nothing (tm's didn't, until 2026-12-01) | anything in this repo |
| OS packages (apt/apk) inside our own images, and the base image's digest under an unchanged `FROM` tag | App repo: each shipping `Dockerfile` stage runs `apt-get upgrade -y` / `apk upgrade --no-cache` with its installs; `build.yml` | **A weekly no-cache rebuild** in the app repo's `build.yml` (its `patch_rebuild` input, started Wednesdays 12:35 UK by the Mac's github-schedule pipeline, the day after Dependabot; not GitHub's own late-running `schedule`, SCHEDULE.md), `no-cache` for that input so the package layer really re-runs. Tests first, the usual `1.YYYYMMDD.RUN` tag, Flux rolls it out: each app redeploys weekly with the same code. Standard set 2026-12-11 (tm `23b7de0d`); in place in every CI-built app repo since 2026-12-12 (in opsimath and mg-reporting the input is on `ci.yml`, which starts `build.yml` via `workflow_run`); indi-allsky-web and isfdb-adapter still to come, see "What isn't covered yet" | Dependabot (it moves only the `FROM` line) |
| Tag of our own image (`ghcr.io/ennui2342/*`) | Manifests here, with a `# {"$imagepolicy": ...}` marker | **Flux image automation** (`flux-system/*-image-automation.yaml`) | Dependabot (ignored in `.github/dependabot.yml`) |
| Tag of a plain upstream third-party image | Manifests here | **This repo's Dependabot**, for directories listed in `.github/dependabot.yml`; otherwise a human or the `#~upgrade` specialist, until moved | Flux image automation |
| Fork tag (`127.0.0.1:30500/*`) and its recipe (`trivy/patched-images/<name>/Dockerfile`) | Manifests + `trivy/` | **Reconcile scanner** tasks, worked by the `#~upgrade` specialist | Dependabot (ignored; it can't reach the LAN registry anyway) |
| Things installed from GitHub releases, not images (FreshRSS extensions) | The pin in this repo, listed in `trivy/release-watch.yaml` | **Release watch** tasks (weekly, in the cve-scanner's `notify` step), worked by the k8s agent | Dependabot, Trivy (can't see them) |
| Helm chart version | `HelmRelease.spec.chart.spec.version` range | **Flux**, inside the range | Dependabot (can't read Flux HelmReleases) |
| Everything running | — | **Trivy, audit only** | — |

App-repo Dependabot and this repo's Dependabot never meet: one changes what goes *into* our
images, the other changes which *third-party* tag a manifest points at. The only shared ground,
our own image tags, belongs to Flux, and this repo's Dependabot ignores `ghcr.io/ennui2342/*`.

### A fork's lifecycle (and how ownership hands over)

1. An upstream image has a fixable CVE but no fixed upstream release. We fork it: rebuild with
   updated packages (`trivy/patched-images/<name>/Dockerfile`), push
   `127.0.0.1:30500/<name>:<version>-patched[-YYYYMMDD]`, point the manifest at it, and record
   it in `trivy/patched-images.yaml`. From now on only the reconcile scanner owns that line;
   Dependabot ignores `127.0.0.1:30500/*`.
2. Every week the cve-scanner scans the **fork itself** (since 2026-11-29; before that it
   couldn't reach the local registry, see "History"). New fixable CVEs in the fork file an
   `Update <fork>` task. That evening (Monday 21:50) the `patched-refresh` aswarm pipeline
   (`trivy/patched-images/refresh.py`) claims those tasks, rebuilds every fork from its
   Dockerfile against a fresh base, and deploys the rebuild from 22:00 only if it scans cleaner,
   reverting it if it doesn't roll out. It closes the task when the rebuild is clean, and
   otherwise hands it back to the agents with a note: what's left needs a pinned dependency
   bumped, the recipe changed or an upstream rebase, which is agent work.
3. Every week the reconcile scanner also scans the **plain upstream** image and any newer
   upstream tag. When upstream has caught up it files a `<cli.reconcile-scanner` task: revert
   the manifest to the upstream tag and drop the entry.
4. Once the manifest names the upstream tag again, Dependabot owns it from its next run (if
   that app's directory is in `.github/dependabot.yml`), with the usual cadence and cooldown.
5. The reverse also works: if a Dependabot bump brings in an upstream version with an unfixed
   CVE, the next scan flags it and a fork is made *at that newer version*, handing the line to
   the reconcile scanner.

**Residuals no rebuild can fix** (the app's own vendored libraries, an upstream Go binary: wallabag 2.6's Symfony 4.4 line, grafana 11.6's Go modules) are recorded per fork as `accepted_residual` in `patched-images.yaml`: the CVE IDs, and `tracked_by`, the open task whose fix clears them (the major upgrade or migration). The cve-scanner doesn't file those IDs, so the fork gets no weekly "rebuild it" task, and an open `Update <fork>` task with only accepted IDs left is closed. Anything else in the fork (a new CVE, any OS package) still files, with a note saying how many were left out. When `tracked_by` closes, the acceptance lapses and everything files again, with a note to re-check the list. So: when you find a fork's leftovers are upstream-only, confirm it, make sure a task tracks the real fix, and add the IDs (never OS packages, never wildcards). Until 2026-12-11 these re-filed every Monday (tm `92ecf634`); a `§wait` didn't stop it, since each weekly rebuild's new tag is a new task.

Routine rebuilds are automatic since 2026-12-09 (tm `cf6afaff`); the specialist handles what a rebuild can't fix. `auto_refresh: false` in `patched-images.yaml` opts a fork out (kustomize-controller and source-controller: a broken one couldn't apply, or fetch, its own revert).

## Deploy routes

There are two ways a change reaches the cluster, and they aren't alternatives:

- **Flux image automation** handles exactly one kind of change: a new image tag for an app that
  already exists. Our CI pushes `1.YYYYMMDD.RUN`, Flux commits the tag bump here and rolls it
  out. This is the default for every app we build.
- **A tm task assigned to the k8s agent** (`+cli.claude-code.k8s`, started by the agent
  dispatcher in its deploy hours, 06:00–19:00; see the `agent-orchestrator` skill) is how anything else gets here from outside a k8s session: a new
  app, manifest or config changes, secrets, schema-coupled releases. It stays. What it should
  not be is the routine route for image tag bumps.

Third-party image tags move by Dependabot PRs on this repo (patch/minor auto-merge in safe
hours, majors wait), or still by hand where an app isn't in `.github/dependabot.yml` yet.

### Exceptions: apps whose tag still moves by hand

| App | Why | Route forward |
|---|---|---|
| `indi-allsky-web` (allsky) | Must match the indi-allsky version on the camera Pi | Weekly patch rebuild at the same upstream commit (no coupling), then one shared version pin both sides follow: tm `bd73ad88` |
| `isfdb-mirror` (isfdb-adapter) | Built on the Mac and pushed to the local registry; predates CI | CI to GHCR + Flux automation: tm `48040ef7` |
| FreshRSS extensions (`Af_Readability`, pinned by version and sha256 in `freshrss/extensions-install/install.php`; `WallabagButton`, installed by hand) | Release zips from GitHub, not images, so neither Dependabot nor the CVE scan sees them | In place since 2026-12-30 (tm `e69d1392`): the weekly cve-scanner's release watch (`trivy/release-watch.yaml`) files an `Update <name> to <version>` task on a new release, and the k8s agent does the update. `WallabagButton` gets pinned in `install.php` too at its next release (the task says so) |
| Third-party apps not yet in `.github/dependabot.yml` | Not moved yet | tm `da4822f8`, a few at a time |

Predbat was "bump by hand, on purpose" because it releases several times a week and drives the
battery. Since 2026-11-29 it is the first app on this repo's Dependabot: one PR a week (Tuesday
11:00), only releases at least 7 days old, patch and minor auto-merge, majors wait.

### When rollouts may happen

The night is split so that agents, apps and the battery never collide (SCHEDULE.md, Europe/London):

| Window | What it's for | Rollouts and restarts |
|---|---|---|
| 22:00–02:00 agent maintenance | Unattended upgrade/health work (the agent dispatcher starts the k8s agent 22:00–01:10, one task at a time) | Yes, anything; finished by 02:00. No app job may be scheduled here |
| 02:00–05:00 app jobs (quiet) | Battery cheap charge **and** apps' nightly batch jobs (opsimath 02:30–04:50) | **None**, for any workload |
| 05:10–05:55 node maintenance | Node reboots | Nothing else starts |
| 16:00–19:00 peak | Battery peak export | None for HA, Predbat, MQTT, modpoll |
| Daytime | Human work, `#~deploy` tasks, auto-merges | Yes (outside the peak for the battery path) |

How each automated route stays in its lane:

- **Agents**: the agent dispatcher starts upgrade/health work only 22:00–01:10 (since 2026-12-11; the agent-orchestrator before that); every
  specialist checks the clock (Gate W) before a rollout and defers in the app jobs window.
- **Dependabot auto-merges**, here and in app repos, merge only on weekdays 10:00–15:00 UK (the
  workflow checks the time; app repos' sweeps are started by the Mac's github-schedule pipeline,
  this repo's merge runs when Dependabot opens or updates the PR). Version-update PRs are scheduled inside those hours; a security PR
  that opens outside them waits for its next rebase or the next weekly run.
- **Flux image automation** rolls out whenever an app's CI pushes. CI runs on merges, so it
  follows the merge hours above, or a human push, which is a human's choice of time.

## Coupled systems

When two things must move together (indi-allsky's Pi and web receiver today), don't make a human
keep them in step:

1. **Split patching from upgrading.** Rebuild each side at its current app version with fresh
   libraries and base image, automatically. Most CVEs (indi-allsky-web's are all in Python
   libraries) go away with no coordination at all.
2. **One pin, every side follows it.** Keep the shared version in one place (the upstream tag in
   the indi-allsky-web repo); bump it on a slow cadence; CI builds one side from it, and the
   other side (a timer on the Pi) reads the same pin and upgrades itself.
3. **Measure the coupling before engineering around it.** "Must match" is often caution. Find
   out which side must move first and how big a gap is tolerated, and put that check at the joint.

## The auditor: cve-scanner

`monitoring/cve-scanner` (`trivy/trivy.yaml`), Mondays 03:30 UK time (1h limit). Every run:

1. **`scan`**: `trivy kubernetes` over every workload (OS packages, language packages, Go
   binaries; HIGH and CRITICAL with a fix available).
2. **`list-images`** + **`own-scan`**: `trivy kubernetes` can't read our own or forked images
   (inside the pod `127.0.0.1:30500` is the pod itself, and it asks for an amd64 variant our
   arm64-only images don't have). So every `ghcr.io/ennui2342/*` and `127.0.0.1:30500/*` image a
   workload runs is listed from the workload specs and scanned again with `trivy image
   --platform linux/arm64`, through the registry's Service address, logged in to GHCR with the
   read-only `ghcr-read` token (for private mg-reporting).
3. **`discover-newer-tags`** + **`reconcile`**: for each fork, scan its upstream and any newer
   upstream tag (see "A fork's lifecycle").
4. **`notify`** files and maintains tm tasks (all `<cli.cve-scanner`, routed `#~upgrade` unless
   noted):

| Task | When | Notes |
|---|---|---|
| `Update <image> — N CRITICAL + M HIGH fixable CVEs` | An image has fixable CVEs (OS or library) | One per image, deduped; rewritten when the CVE set changes; closed when clean. A tag bump (upstream or patched-refresh) retitles the same task to the new tag, keeping a §wait task's triage, rather than filing a new one. Own images: library CVEs appear only after 14 days (Dependabot's grace), and the note says the fix belongs in the app repo. Forks: the note says rebuild the fork; `accepted_residual` IDs are left out |
| `Shared CVE set in N images (<route>) — ...` | Two or more images have the identical fixable CVE set and one fix route: local forks/builds, our app images, or third-party images in the same namespace (one chart) | One task for all of them instead of one each (tm `b2df07a3`); `* Images:` lists them. Open per-image tasks fold into it; §wait or deferred ones stay. Reused when the set shifts; closed when none is flagged. patched-refresh claims it when it lists one of its forks, closes it only if it refreshed every listed image clean |
| `Replace EOL base of <image>` | The image's OS is end-of-life | EOL distros publish no advisories, so a clean CVE count means nothing |
| `Upgrade k3s ...` (`#~k3s-upgrade`) | `rancher/*` images have CVEs | One task for all bundled images; human-scheduled |
| `CVE scanner could not scan N image(s)` (`#~health`) | Any image no pass could read | Tasks for unscanned images are kept open, never closed on missing data |
| `Update <name> to <version>` (`<cli.release-watch`) | An entry in `trivy/release-watch.yaml` has a newer GitHub release than the one we run | One per entry; closed once we run the newest. `Release watch could not check N item(s)` (`#~health`) is filed when a check fails |
| `<cli.reconcile-scanner` tasks | Upstream of a fork has caught up, or a newer tag improves on it | See "A fork's lifecycle" |

At most 25 new tasks per run, worst first (sized to the orchestrator's ~7 upgrade/health tasks a night); the rest wait for next week (the Discord summary says
how many). `DRY_RUN=1` on the notify container reads tm and prints what it would do without
filing or posting, for testing changes against a real scan.

`§wait` on any of these tasks means "triaged, leave it": the scanner won't rewrite or re-file it, but it still closes it once the image is no longer flagged (or, for a reconcile task, once a newer task replaces it, the fork is already rebased past its tag, or the fork is retired). Until 2026-12-08 `§wait` tasks were never closed, so a task parked on another repo's PR stayed open after the fix shipped. If tm can't be read, the scanner fails the Job rather than treating it as "no tasks".

## What isn't covered yet

| Gap | Task |
|---|---|
| Devices off the cluster have no patching or scanning: the indi-allsky camera Pi, the WeeWX Pi (192.168.0.220), the NAS (TerraMaster TOS), Frigate's containers on the Mac Studio, the birdbox camera, Ring/FoxESS/router firmware, microcontrollers | `3b13afca` |
| Dependabot patch/minor PRs now merge themselves in every app repo, but in allsky-meteors, indi-allsky-web and isfdb-adapter the gate is only a smoke test (the image builds and the code imports), since they have no unit tests. A 0.x library's "minor" bump can break an API and still pass a smoke test | `5342d2e2` |
| isfdb-adapter built by hand, so its Dependabot PRs never deploy | `48040ef7` |
| indi-allsky-web never rebuilt (Pi coupling) | `bd73ad88` |
| Most third-party image tags still bumped by hand | `da4822f8` |
| OS packages inside indi-allsky-web and isfdb-mirror (apt/apk) still have no owner: Dependabot moves only the `FROM` line, and a cached build doesn't re-run the package layer (birdbox's ffmpeg, 2026-12-07). The weekly no-cache rebuild in "Who updates what" (`23b7de0d`) is in place for birdbox, home-energy, tm, mg-reporting, opsimath and allsky-meteors (their tasks closed 2026-12-11/12) and rsscast (2026-12-31); these two get it once they build in CI | indi-allsky-web `bd73ad88`, isfdb-adapter `48040ef7` |
| rsscast's Dependabot alerts and security updates are off in the repo settings (its weekly version updates and sweep are in place) | `1a549f6a` |
| Flux reports an app deployed once applied, even if it then crash-loops (every Kustomization is `wait: false`) | `7c0c5922` |

## Adding a new app

- Its repo has Dependabot (copy opsimath's or home-energy's `.github/dependabot.yml` and
  `.github/workflows/dependabot.yml`: patch/minor PRs labelled `automerge`, a weekday sweep merges
  the green ones with the built-in token and then starts the build with `workflow_dispatch`; in a
  private repo the sweep job also needs `checks: read`, or it can't see the checks and fails; no
  personal token, `AUTOMERGE_TOKEN` was retired 2026-12-01), Dependabot alerts and security
  updates turned on, a `ci.yml` `test` job on pull requests, and a `build.yml` pushing
  `1.YYYYMMDD.RUN` tags plus the Discord notify job (global `CLAUDE.md`). `build.yml` has a
  `patch_rebuild` input that sets `no-cache` (copy tm's), which the Mac's github-schedule pipeline
  finds and starts weekly, like the sweep, with no per-app setup (never GitHub's `schedule`), and every shipping
  Dockerfile stage runs `apt-get upgrade` / `apk upgrade` ("Who updates what", OS packages).
- Its manifests use Flux image automation (`flux-system/<app>-image-automation.yaml` + the
  `$imagepolicy` marker). Not doing so is an exception: write down why, here and in `CLAUDE.md`,
  with a task for the route forward.
- Any third-party image it runs is a plain upstream tag in a directory listed in
  `.github/dependabot.yml`, or a fork recorded in `trivy/patched-images.yaml`.
- Its daily-or-rarer jobs run in the 02:00–05:00 app jobs window (finished by 05:00) or in the
  daytime, never 22:00–02:00 (the agent maintenance window). Jobs hourly or more often are fine
  anywhere but must tolerate a restart.
- If it's a Rails app, its background jobs are alerted on by default, provided it meets the short list
  in RUNBOOK "Rails background job alerts" (default log format, Solid Queue, namespace named after the
  project). Any other app with its own scheduler needs its own failed and never-ran rules.
- Its Dependabot auto-merge has the weekday 10:00–15:00 UK guard, and its version updates are
  scheduled in those hours.

## Exposure, briefly

For the attack surface rather than patching, the facts are in `CLAUDE.md`; the shape is:

- **Internet-facing**: only routes that explicitly name the `public`/`publictls` Traefik entry
  points, the only ones the router forwards to (RUNBOOK, "Router port forwards"). Today: `epigone.ecafe.org` (Home Assistant) and the
  read-only `zephyr.ecafe.org` gallery (GET/HEAD allowlist). `web`/`websecure` are the defaults
  and are LAN/Tailscale only.
- **Tailscale**: operator ingresses for a few apps, and the `webdav` Funnel.
- **Internal-only**: everything on `*.k8s.ecafe.org`. Anything with a settings UI (Predbat) must
  never be put on a public entry point.
- **Secrets**: SOPS+age in git (`*-secret.yaml`); prefer incoming webhooks over bot tokens.

## History

- **2026-11-29**: survey of app-level security updates. Found:
  - only opsimath fully auto-patched its libraries
  - the cve-scanner dropped every library CVE (it kept only OS results)
  - the cve-scanner couldn't scan 28 images at all, without saying so: every local-registry fork, and our arm64-only or private GHCR images, which is most of our own apps

  The "own apps came out clean" reading of earlier scans was an artifact of that. Fixed the scanner (second pass, library CVEs, fail-loud), added this repo's Dependabot (Predbat first), added Flux automation for allsky-meteors, and wrote this file.
