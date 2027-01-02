# Schedule: maintenance windows and the batch schedule

When things may run, and what does run, on and around the homelab cluster. It has two parts:
- **The windows**: the policy, ITIL's "change schedule": when disruptive work is allowed and
  where batch jobs go.
- **The batch schedule**: the register of every daily-or-rarer job, whatever schedules it.

Read it before scheduling anything, moving a job, or doing anything disruptive at night.
**All times Europe/London.**

It covers everything that runs on or touches the cluster:
- CronJobs, and node-local cron and systemd timers
- jobs that apps schedule themselves (Solid Queue `config/recurring.yml`, a third-party app's
  built-in nightly tasks)
- the Mac's aswarm pipelines
- automated merges that trigger rollouts
- agent work

`LINT.md` has the checkable form of these rules; `SECURITY.md` has the update routes these
windows govern.

**Who keeps it true:**
- The deploy and upgrade specialists update the batch schedule in the same commit as any job they
  add, move or re-time ("Keep the records current" in their prompts).
- The fortnightly fleet audit rebuilds the list every run from every live source (CronJobs, app
  schedulers in `~/projects/*`, aswarm pipelines, node cron and timers) and fixes or tickets any
  drift (its "Phase 1b").

So a job missing from the batch schedule is a bug. Anyone adding or moving one updates it in the
same commit.

## The windows

The night is split so that agent maintenance, app batch jobs and the battery each have their own
space and never overlap. **Overnight, only three things run: agent maintenance (22:00–02:00),
app jobs (02:00–05:00) and node reboots (05:10–05:55)**, plus jobs frequent enough to be
exempt. Nothing else is scattered through the night.

| Window | For | What's allowed |
|---|---|---|
| **22:00–02:00** agent maintenance | Unattended upgrade and health work | Anything may be rolled out, restarted or rebuilt, battery path included. No app job may be scheduled here. |
| **02:00–05:00** app jobs (quiet) | Every overnight batch job, and the battery's cheap charge | Batch jobs only. No planned disruption to any workload or node. |
| 05:00–05:10 | Buffer | Never schedule time |
| **05:10–05:55** node maintenance | Health-gated node reboots | Nothing else starts |
| **16:00–19:00** peak | The battery's peak export | No planned disruption to the battery path |
| 06:00–22:00 daytime | Human work, deploys and project-agent merges (start 06:00–19:00), auto-merges | Background jobs only with a written reason |

- **Agent maintenance, 22:00–02:00.** The agent dispatcher starts the k8s agent on upgrade and
  health work from 22:00 to 01:10, one k8s task at a time (since 2026-12-11; before that the
  agent-orchestrator did, one task per tick). They may roll out,
  restart and rebuild anything, battery-path work included, since the battery is idle.
  - The window is theirs alone: deploys may only start 06:00–19:00, so a 3-hour deploy can't
    spill into it (two did on 2026-11-30, and no upgrade ran that night).
  - Work must be finished by 02:00. A specialist's deadline is the earlier of its 3-hour limit
    and 01:55. One that can't roll a change out and verify it by then leaves it for the next
    night.
  - **No app may schedule a daily-or-rarer job to start or run here**, so an upgrade never lands
    mid-job.
  - The fortnightly fleet audit also runs here, and on Mondays the patched-image refresh, which deploys from
    22:00 and stops committing at 00:45 so its rollout check and any revert finish before 02:00.
- **App jobs, 02:00–05:00.** **Every overnight batch job runs here**, whatever schedules it: an
  app's own scheduler, a third-party app's built-in nightly tasks (Home Assistant's purge and
  backups), a CronJob, a node-local cron, or an aswarm pipeline.
  - The battery shares the window: Predbat runs it live through HA, with no fallback on the
    inverter. The Octopus Flux cheap charge is 02:00–05:00, and Predbat switches modes at 02:00
    and 05:00.
  - Both need everything left alone, so it's also quiet: **no planned disruption to any workload
    or node**. That means no rollouts, restarts, image bumps, reboots, drains or k3s upgrades,
    whether by an agent, an automated merge or Flux image automation.
  - A human may override for a genuine emergency.
- **Node maintenance, 05:10–05:55.** The health-gated reboots (`node-provisioning/`): master
  05:10, `k8s-1` 05:20, `k8s-2` 05:30, `k8s-3` 05:40, each only if a reboot is pending.
  - **Nothing else may start in it.**
  - The reboots don't check for running jobs, which is why the app jobs window ends at 05:00 by
    finish time, with 05:00–05:10 as buffer. The buffer also keeps the 05:00 Predbat switch
    clear.
- **Peak, 16:00–19:00.** The battery's peak-export window; Predbat switches at 16:00 and 19:00.
  - **No planned disruption to `home-assistant` (HA, Predbat, ring-mqtt), `default/mosquitto`
    or `default/modpoll`, or to the nodes they run on.**
  - Other apps are unaffected.
- **Daytime, 06:00–22:00.** For human work, `#~deploy` tasks (which may start 06:00–19:00) and
  Dependabot auto-merges (weekdays 10:00–15:00 only).
  - **A daily background job runs in the daytime only for a written reason**, recorded in the
    batch schedule: it must avoid something that's busy at night, or its output is meant to
    be seen at a particular time. Check the reason is real: mg-reporting's collectors were
    exempted as "business hours" on 2026-11-29 without anyone checking, and weren't.
  - Everything else goes in the app jobs window.

## Rules for any scheduled job

- **A window is a finish line, not a start line.** A job's whole run, from its start to its hard
  time limit, must fit inside its window, so nothing is still running when the next window
  begins. Enforce it with a real limit, not an estimate:
  - `activeDeadlineSeconds` on a CronJob (it covers retries too)
  - `timeout:` on an aswarm agent
  - the specialists' own deadline in the agent window

  **Set a limit from the job's measured run times** (its past Jobs' durations), never a guess:
  a too-tight limit kills the job, as one did on 2026-11-30.

  Where a job has no hard limit (an app's internal scheduler, such as Solid Queue), its start
  plus **twice** its usual run time must fit, and the usual run time goes in the batch schedule.
  **05:00–05:10 is buffer for overruns, never schedule time.**
- **Exempt:** jobs that run hourly or more often because the work is genuinely continuous
  (monitoring, a live bridge, near-live processing, a product feature that's hourly by nature)
  and is harmless to miss once. **A daily job split into hourly runs or retries is not exempt**:
  it's a batch job and goes in the app jobs window. Examples: the NAS
  monitors, health-monitor, allsky-meteors, Solid Queue's hourly cleanups, opsimath's 15-minute
  catalogue report, FreshRSS's 30-minute feed refresh, the dictionary bot's hourly word (aswarm, 09:00–23:00). They run through every window and must
  tolerate a restart.
- **Use `timeZone: Europe/London`** on every daily-or-rarer CronJob (and `timezone:` on aswarm
  cron connections). A UTC schedule drifts an hour against these windows every summer. The last
  UTC ones moved on 2026-11-29.
- **Clock changes are safe by construction.** UK clocks change at 01:00 UTC, so the hour that
  vanishes in March and repeats in October is **01:00–02:00 local**, the last hour of the agent
  window.
  - The app jobs window, the node reboots and the battery windows always happen exactly once, at
    the same UK times. Octopus's tariff windows are in UK time too.
  - The agent window just loses two ticks in March and gains two in October, which is harmless.
  - So **never schedule a daily job between 01:00 and 02:00 local**: it would be skipped one
    night a year and run twice on another. The agent-window rule already forbids it, which is
    the point.
- **Merges that deploy follow the schedule too.** A Dependabot auto-merge builds and rolls out,
  so it only merges on weekdays 10:00–15:00 UK, here and in every app repo. The workflow checks
  the time.
- **Never rely on GitHub Actions' `schedule:` for a time.** It ran our workflows hours late, or not at all (tm `86ee76bc`). Give the workflow a `workflow_dispatch` trigger and start it
  from the Mac's github-schedule pipeline.

## The batch schedule

Every daily-or-rarer job. Windows are in bold. "Limit" is the hard limit, or "~" for a usual
run time where there's no limit.

| When (UK) | Job | Defined in | Limit | Notes |
|---|---|---|---|---|
| every 30 min | agent-dispatcher (aswarm) | `/Volumes/SSD/pipelines/agent-dispatcher.yaml` (`~/projects/agents/dispatcher/live.py`) | project agents 1h each, in the tick; the k8s agent 3h, and 01:55 at night, in a detached worker | Ticks queue if one runs late. Project agents start 06:00–19:00 (3 at once, 10 a day). The k8s agent: one at a time; deploy work starts 06:00–19:00, upgrade/health 22:00–01:10 (15 a day). Replaced agent-orchestrator 2026-12-11. |
| Mon 21:50 | patched-refresh (aswarm) | `/Volumes/SSD/pipelines/patched-refresh.yaml` (script `trivy/patched-images/refresh.py`) | last commit 00:45, rollout wait 40 min, pipeline 3h55 (01:45) | Rebuilds the patched images on the Mac and deploys the ones that scan cleaner. **Starts 10 minutes before the window by design:** it claims the week's fork tasks (`§started`) before the dispatcher's 22:00 tick and only builds on the Mac until then; it never commits before 22:00 |
| **22:00–02:00** | **agent maintenance window** | | | |
| 22:00 (1st, 15th) | fleet-audit (aswarm) | `/Volumes/SSD/pipelines/fleet-audit.yaml` | 2.5h (prompt), 3h (pipeline) | Hygiene audit; fixes or tickets, including this file's drift |
| 01:50 | Home Assistant solar-forecast snapshot | an HA automation (read by home-energy-monitor) | | **Out of place.** In the agent window and in the 01:00–02:00 clock-change hour. Move it into the app jobs window: tm `84e1abe8` |
| **02:00–05:00** | **app jobs window (quiet): cheap charge + every overnight batch job** | | | |
| 02:00–04:36 | mg-reporting collectors (Solid Queue) | `~/projects/mg-reporting/config/recurring.yml` | ~1 min each | Six sources, first attempt 02:00–02:25 (five minutes apart), then retried every 30 minutes: five of them until 03:55, OSM until 04:35 (six tries, since Overpass 502s at 02:05–03:05 on 2 Dec lost the day; `DailyCollectJob::MAX_FAILURES` is 6, mg-reporting #10, `2d92af1`). Each source is collected at most once a day, so later retries do nothing once it has worked. mg-reporting's `recurring_schedule_test.rb` requires every run to start before 04:40, leaving 20 minutes of the window for HTTP time limits (was hourly 06:20–21:55 until 2026-12-01, mg-reporting #1) |
| Mon 02:00 | isfdb-refresh (CronJob) | `isfdb/refresh-cronjob.yaml` | 1h | Weekly ISFDB reload. Dumps are dated Saturday, so Monday leaves a day's margin (was Sun 08:00 until 2026-11-29) |
| Mon 02:15 | os-eol-scanner (CronJob) | `os-eol-scanner/cronjob.yaml` | 2 min | (was Mon 07:30) |
| 02:10 | birdbox-render-nightly (CronJob) | `birdbox/render-cronjob.yaml` | 45 min | Finishes yesterday for the zephyr.ecafe.org Nest box tab (timelapse, nest frame, best clips fetched from Frigate on the Mac, construction film) and posts the `#birdbox` digest. Limit a first estimate: re-set from measured runs (3 min on 2026-12-15). The 15-min `birdbox-render-live` is near-live and exempt |
| 02:15 | rsscast-night (aswarm) | `/Volumes/SSD/pipelines/rsscast-night.yaml` (`~/projects/agents/rsscast-night/run` runs rsscast's `worker/script/nightly`) | 2h30 (04:45); the script stops itself after 2h25 | Chooses articles with Claude, records them in Docker on the Mac and uploads the audio to rsscast's server (tens of MB a night, through its Tailscale ingress). Rsscast's estimate was 35 min; re-set from measured runs. Overlaps competitor-keeper, which mostly waits on Claude. If it never runs, rsscast's 04:50 `night_check` alerts. Live since 2027-01-01 (agents PR 14): the first night ran to 03:49, about 1h35 |
| 02:30 | competitor-keeper (aswarm) | `/Volumes/SSD/pipelines/competitor-keeper.yaml` | 2h | C&C briefing, emailed when done; the Monday edition also does the monthly checks (was 08:15) |
| Mon 02:30 | syncthing-conflict-monitor (CronJob) | `syncthing/cronjob.yaml` | 1h30 (38–47 min in December 2026, growing) | Limit raised from 1h on 2027-01-01. A slow run can overlap the start of cve-scanner (was Mon 09:00) |
| 02:05 | opsimath `isfdb_image_backups` (Solid Queue) | `~/projects/opsimath/config/recurring.yml` | stops itself after 2h40 (04:45) | Checks Google Drive for new ISFDB image backups: seconds on most nights. On the few nights a new set appears it downloads at ~1.6 MB/s (19 GB, so spread over several nights) to `isfdb_images/` on the opsimath-storage PV. Live since 2026-12-28 (opsimath PR 86) |
| 02:10 | opsimath `cover_cache_warm` (Solid Queue) | `~/projects/opsimath/config/recurring.yml` | stops starting fetches after 45 min (02:55) | Saves the covers our printings link to on other websites (Open Library, Amazon, small sites): up to 1,000 a night, one request at a time, about 100 MB a night to the opsimath-storage PV for about two weeks from 2026-12-30, then only new ones. The morning digest job warns in Discord if it hasn't run for 3 days (was 04:40 until 2026-12-29, opsimath PR 105) |
| 02:20 | opsimath `periodical_sync` (Solid Queue) | `~/projects/opsimath/config/recurring.yml` | ~ a few seconds a magazine (estimate; three magazines on 2026-12-28, up to ten expected) | Each magazine's issues from isfdb-adapter, one request per ISFDB magazine record. Live since 2026-12-28. |
| 02:30–04:30 | opsimath nightly batch (Solid Queue) | `~/projects/opsimath/config/recurring.yml` | ~ each job | line wants 02:30, known editions 02:40, wishlist 02:50, selling nightly 03:10 (~30 s), anchored refresh 03:30, decision sweep 03:45, mobile snapshot 03:55, eBay sweep 04:00 (~15 min; also searches magazines since 2026-12-28, about 25 s for one), new releases 04:20 (~5 s), digest 04:30 (~1 s). Selling orders every 15 min is near-live and exempt. opsimath's `recurring_schedule_test.rb` keeps every nightly job starting inside 02:00–05:00 |
| 02:40 | pvc-usage-monitor (CronJob) | `pvc-usage-monitor/cronjob.yaml` | 45 min (900s per directory, 2400s SSH loop) | Per-PVC `du` on the NAS against each PVC's requested size. Was every 2h (UTC) until 2026-12-11; moved here because the walk grew to ~10 min of NAS stat load (tm `f508e8d5`). Finishes before the 03:30 jobs |
| Sun 03:20 | cleanup-sweep (aswarm) | `/Volumes/SSD/pipelines/cleanup-sweep.yaml` (`~/projects/agents/cleanup-sweep/run`) | 30 min (03:50) | No agent, Mac only: never touches the cluster or k8s's worktrees. Removes finished worktrees and the containers of worktrees that are gone, prunes old Docker images and build cache, and reports the rest to #homelab. Overlaps rsscast-night, whose running containers' images Docker won't prune. Live since 2027-01-02 (agents PR 16) |
| Mon 03:30 | cve-scanner (CronJob) | `trivy/trivy.yaml` | 1h | Weekly Trivy scan + own-scan pass; files the week's CVE tasks before the Monday 21:50 patched-refresh and the 22:00 agent ticks. Measured 19m36s (2026-11-30), 18m39s (2026-12-07), 22 min (2026-12-14). After isfdb-refresh and syncthing-conflict-monitor so the NFS-heavy Monday jobs don't overlap (was Mon 07:00 until 2026-12-11, tm `e319dcf9`) |
| 03:30 | master datastore backup (node cron) | master's root crontab, `master-backup/k3s-backup.sh` | ~1 min | |
| 04:12 | Home Assistant recorder purge | HA built-in | | HA's default time; not checked against its config (tm `84e1abe8`) |
| ? | Home Assistant automatic backups | HA, Settings → System → Backups | | If enabled, possibly HA's default of ~04:45 plus a random delay of up to an hour, which could run into 05:10. Set a fixed time inside the window: tm `84e1abe8` |
| 04:30 | home-energy-monitor (CronJob) | `home-energy/cronjob.yaml` | 15 min | (was 06:15) |
| 04:40, 04:50 | rsscast `prune_packages`, `night_check` (Solid Queue) | `~/projects/rsscast/server/config/recurring.yml` | ~ seconds each | Deletes old audio packages; checks that a night's audio was made and logs an `[Alert]` if not. Late on purpose: the check follows the Mac night worker's hard stop (04:45). Its hourly jobs (collection at :07, mark-read at :37, job cleanup at :12) are continuous and exempt. Live since 2026-12-31 |
| 04:38 | mg-reporting `check_briefing` (Solid Queue) | `~/projects/mg-reporting/config/recurring.yml` | ~ under 1 s | Posts to #briefing if the Mac's competitor-keeper sent nothing. Late on purpose: it follows the keeper's hard stop (04:30). Live since 2026-12-26 (mg-reporting PR 20) |
| **05:10–05:55** | **node maintenance window: reboots, if pending** | `node-provisioning/` timers | | |
| ~06:00–07:00 | apt-daily-upgrade (node timer) | stock Ubuntu, every node | | Jittered. A kernel it installs reboots in the next night's slot |
| weekdays 09:00 | project-audit (aswarm) | `/Volumes/SSD/pipelines/project-audit.yaml` (`~/projects/agents/project-audit/run`) | 5 min | **Daytime by design:** files each listed project's monthly audit task (opsimath only so far) for its own agent, which the dispatcher starts 06:00–19:00. Runs every weekday so a day with the Mac off doesn't lose a month; with nothing due it only reads tm |
| weekdays 10:35, 12:35, 14:35 | github-schedule (aswarm): Dependabot auto-merge sweeps | `/Volumes/SSD/pipelines/github-schedule.yaml` (`~/projects/agents/github-schedule/run`) starts each app repo's `.github/workflows/dependabot.yml` | 10 min | **Daytime by design:** merges deploy; the workflow merges only on weekdays 10:00–15:00 UK. Started from the Mac because GitHub ran the workflow's own cron (10:30, 12:30, 14:30 UTC, kept as a backup) hours late, almost always outside those hours (tm `86ee76bc`). Live since 2026-12-23 |
| Wed 12:35 (retry 14:35) | github-schedule (aswarm): weekly patch rebuild of our own images | the same pipeline starts each app repo's `build.yml` with `patch_rebuild` (no-cache); in opsimath and mg-reporting, `ci.yml`, whose success starts the build | 10 min to start them | **Daytime by design:** each rebuild deploys (Flux image automation), so it sits in the weekday 10:00–15:00 UK window, the day after Tuesday's Dependabot run. Live since 2026-12-23 in the six repos that build in CI. indi-allsky-web and isfdb-adapter join once they build in CI |
| 12:00 | allsky-expire (CronJob) | `allsky/expire-cronjob.yaml` | 1h (7–12 min in December 2026) | **Daytime by design:** the camera uploads all night, so night is when the images volume is busiest |
| Sun 17:00 | light-cambridge-new-releases (aswarm) | `/Volumes/SSD/pipelines/light-cambridge-new-releases.yaml` | | **Daytime by design:** posts the week's new releases at The Light Cinema to Discord, timed to be read. (Doesn't touch the cluster) |
| **16:00–19:00** | **peak: battery path protected** | | | |

## History

- **2026-11-26**: the node reboots moved out of the battery's 02:00–05:00 charge (they were at
  04:15–05:00; tm `6687a9cb`).
- **2026-11-29**:
  - The night was split into agent, app jobs and node windows. Agent upgrades moved from two
    slots (01:00, 06:00) to the 22:00–01:00 ticks.
  - Windows became finish lines.
  - Background jobs moved into the app jobs window.
  - The last UTC schedules moved to UK time.
  - This register moved out of CLAUDE.md into this file.
- **2026-12-09**: the weekly patched-image refresh (Mon 21:50) added, taking routine fork rebuilds
  off the orchestrator's upgrade ticks (tm `cf6afaff`).
- **2026-12-11**: cve-scanner moved from Mon 07:00 into the app jobs window (Mon 03:30) with a
  1h limit, set from its two measured runs (tm `e319dcf9`).
  pvc-usage-monitor moved from every 2h (UTC) to daily 02:40 UK, 45 min limit (tm `f508e8d5`).
- **2026-12-11**: the agent dispatcher took over the k8s agent from the agent-orchestrator
  (retired): same windows, one k8s task at a time, plus untagged k8s tasks it never ran.
- **2026-12-15** (fleet audit): the isfdb-weekly-monitor aswarm pipeline (04:00) was retired
  on 2026-12-06 (its YAML is in `/Volumes/SSD/pipelines/bak/`), so its row went. opsimath's
  selling nightly (03:10) and new releases (04:20) jobs, added since the last audit, were added.
- **2026-12-23**: the Dependabot sweeps and weekly patch rebuilds are started by the Mac's
  github-schedule pipeline instead of GitHub's scheduler, which ran them hours late (tm `86ee76bc`).
- **2027-01-01** (fleet audit): project-audit and mg-reporting's `check_briefing`, both added since
  the last audit, got rows. syncthing-conflict-monitor's limit went from 1h to 1h30, and
  allsky-expire got one (1h), both from measured runs.
