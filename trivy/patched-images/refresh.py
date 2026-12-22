#!/usr/bin/env python3
"""Weekly mechanical refresh of our patched images (trivy/patched-images.yaml).

A patched image is a snapshot: once built it gets no new distro fixes, so the
Monday CVE scan re-flags it a week or two later. Most of those re-flags are
fixed by rebuilding the same Dockerfile against a fresh base. This does that
without an agent, so agent slots go to work that needs judgement (pinned
dependency bumps, upstream rebases, anything this can't fix).

For each frozen-rebuild entry with a build_recipe (and no `auto_refresh: false`):
  1. scan the deployed tag; skip it if it has no fixable CRITICAL/HIGH
  2. rebuild the recipe (--pull --no-cache), scan the result
  3. keep it only if it has fewer fixable CRITICAL/HIGH than the deployed tag
Then, from 22:00 (the agent maintenance window, SCHEDULE.md), push the kept
images, commit the tag bumps to main (Flux rolls them out), wait for each
rollout, and revert any that doesn't come up Ready.

tm: the image's open `Update <image>` task is set §started while this works on
it (the agent-orchestrator only picks open tasks), closed when the new tag is
running, and otherwise reopened with a note saying what the rebuild did. A
`Shared CVE set in N images` task listing the image (cve-scanner groups images
with one CVE set, tm b2df07a3) is claimed the same way and settled once: closed
if every image it lists was refreshed clean, otherwise reopened with a line each. A
failed build, a failed rollout or a crash files its own task. Never silent.

Runs from the aswarm pipeline /Volumes/SSD/pipelines/patched-refresh.yaml, through
~/projects/agents/patched-refresh/run (agents PIPELINES.md), in a dedicated clone,
never a working checkout. Env:
  DRY_RUN=1   build and scan, but push, commit and touch tm nothing
  ONLY=a,b    only these image names (e.g. ONLY=postgres,nginx)
  NO_WAIT=1   don't wait for 22:00 before committing (manual runs, daytime only
              with a reason: a commit rolls the workloads out)
"""
import datetime
import json
import os
import re
import subprocess
import sys
import time
import traceback

import yaml

REPO_URL = 'git@github.com:ennui2342/k8s.git'
CLONE = os.path.expanduser('~/Library/Caches/patched-refresh/k8s')
PULL_REG = '127.0.0.1:30500'      # how manifests name the registry
PUSH_REG = '192.168.0.8:30500'    # how the Mac reaches it
TM_API = 'http://tasks.k8s.ecafe.org'
SOURCE = 'cli.patched-refresh'
TRIVY_CACHE_VOLUME = 'patched-refresh-trivy-cache'
COMMIT_NOT_BEFORE = datetime.time(22, 0)
# Last commit 00:45: a 40-minute rollout wait and a revert still end before
# the window closes at 02:00.
COMMIT_NOT_AFTER = datetime.time(0, 45)
ROLLOUT_TIMEOUT = 40 * 60
DRY_RUN = os.environ.get('DRY_RUN') == '1'
ONLY = {s for s in os.environ.get('ONLY', '').split(',') if s}
NO_WAIT = os.environ.get('NO_WAIT') == '1'

TODAY = datetime.date.today()
claimed = {}   # task id -> task, set §started by this run
summary = {'refreshed': [], 'no_gain': [], 'clean': [], 'failed': [], 'skipped': []}


def log(msg):
    print(f'[{datetime.datetime.now():%H:%M:%S}] {msg}', flush=True)


def run(cmd, check=True, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if check and r.returncode != 0:
        raise RuntimeError(f'{" ".join(cmd)} failed ({r.returncode}): {r.stderr.strip()[-2000:]}')
    return r


def git(*args, check=True):
    return run(['git', '-C', CLONE, *args], check=check)


# --- tm ----------------------------------------------------------------------

def tm_tasks():
    r = run(['curl', '-sf', f'{TM_API}/tasks'])   # open + wait; fails loud
    data = json.loads(r.stdout)
    return data if isinstance(data, list) else data['tasks']


def tm_update(task, status, note=None):
    """Status is a §token on the first line (none = open), like the tm CLI."""
    text = task['text'] + (f'\n* patched-refresh {TODAY}: {note}' if note else '')
    first, _, rest = text.partition('\n')
    first = re.sub(r'\s*§\S+', '', first) + ('' if status == 'open' else f' §{status}')
    task['text'] = first + ('\n' + rest if rest else '')
    if DRY_RUN:
        log(f'DRY_RUN tm {task["id"][:8]} -> {status}: {note or ""}')
        return
    run(['curl', '-sf', '-X', 'PATCH', f'{TM_API}/tasks/{task["id"]}',
         '-H', 'Content-Type: application/json', '-d', json.dumps({'text': task['text']})])


def tm_create(text):
    if DRY_RUN:
        log('DRY_RUN tm create: ' + text.split('\n', 1)[0])
        return
    run(['curl', '-sf', '-X', 'POST', f'{TM_API}/tasks',
         '-H', 'Content-Type: application/json', '-d', json.dumps({'text': text})])


def release(task, note, ref=None):
    """Hand a claimed task back to the agents, saying what this run did."""
    if ref and is_group(task):
        group_notes.setdefault(task['id'], []).append((ref, note, False))
        return
    if claimed.pop(task['id'], None) is not None:
        tm_update(task, 'open', note)


def finish(task, note, ref):
    """This run fixed the image fully: close its task."""
    if is_group(task):
        group_notes.setdefault(task['id'], []).append((ref, note, True))
        return
    claimed.pop(task['id'], None)
    tm_update(task, 'closed', note)


# A cve-scanner "Shared CVE set in N images" task covers several images with the
# same CVE set (tm b2df07a3). It is claimed if any of its images is a fork this
# run refreshes, and settled once at the end: closed if every image in it was
# refreshed clean, otherwise handed back with a line per image.
group_notes = {}   # group task id -> [(ref, note, fully fixed)]
GROUP_IMAGES_RE = re.compile(r'^\* Images: (.+)$', re.M)


def is_group(task):
    return '\n* SharedCVEGroup: ' in task['text']


def group_refs(task):
    m = GROUP_IMAGES_RE.search(task['text'])
    return [re.sub(r'@sha256:[0-9a-f]+', '', i.split(' (', 1)[0]) for i in m.group(1).split('; ')] if m else []


def task_for(ref, tasks):
    """The open task for this image: its own, or a shared-CVE-set task listing it."""
    return next((t for t in tasks if t['status'] == 'open' and
                 (t['text'].startswith(f'Update {ref}') or (is_group(t) and ref in group_refs(t)))), None)


def settle_groups():
    for tid, outcomes in group_notes.items():
        task = claimed.get(tid)
        if task is None:
            continue
        note = '; '.join(f'{r[len(PULL_REG) + 1:]}: {n}' for r, n, _ in outcomes)
        done = {r for r, _, fixed in outcomes if fixed}
        members = group_refs(task)
        if members and set(members) <= done:
            claimed.pop(tid, None)
            tm_update(task, 'closed', note)
        else:
            release(task, note + ('. Not every image in this set was fixed; the rest is for the agents.'))


# --- Discord -------------------------------------------------------------------

def discord(message):
    hook = run(['kubectl', 'get', 'secret', 'discord-webhook', '-n', 'monitoring',
                '-o', 'jsonpath={.data.address}'], check=False).stdout
    if hook:
        hook = run(['base64', '-d'], input=hook).stdout.strip()
    else:   # the cache agents/lib/pipeline.py keeps, for when kubectl can't answer
        cache = os.path.expanduser('~/.config/aswarm-guard/discord-webhook')
        hook = open(cache).read().strip() if os.path.exists(cache) else ''
    if DRY_RUN or not hook:
        log(f'Discord ({"dry run" if DRY_RUN else "no webhook"}):\n{message}')
        return
    run(['curl', '-sf', '-X', 'POST', hook, '-H', 'Content-Type: application/json',
         '-d', json.dumps({'username': 'k8s homelab', 'content': message[:2000]})], check=False)


# --- images --------------------------------------------------------------------

def push_ref(ref):
    return PUSH_REG + ref[len(PULL_REG):]


def docker_push(ref, attempts=4):
    # Docker Desktop sends pushes through its own proxy (192.168.65.1:3128),
    # which has timed out mid-run (2026-12-14, tm 2db5d04b) and worked again
    # seconds later. A push is idempotent, so retry before giving up.
    for attempt in range(1, attempts + 1):
        r = run(['docker', 'push', '-q', ref], check=attempt == attempts)
        if r.returncode == 0:
            return
        log(f'docker push {ref} failed (attempt {attempt}): {r.stderr.strip()[-300:]}; retrying')
        time.sleep(20 * attempt)


def new_tag(tag):
    """Same scheme as the deployed tag, today's date. None if unrecognised."""
    if re.fullmatch(r'1\.\d{8}\.\d{4}', tag):   # mdns-repeater: 1.YYYYMMDD.HHMM
        return f'1.{datetime.datetime.now():%Y%m%d.%H%M}'
    m = re.fullmatch(r'(v?\d[^\s]*?)-patched(?:-\d{8})?(?:-\d+)?', tag)
    if not m:
        return None
    candidate = f'{m.group(1)}-patched-{TODAY:%Y%m%d}'
    n = 2
    while candidate == tag:
        candidate = f'{m.group(1)}-patched-{TODAY:%Y%m%d}-{n}'
        n += 1
    return candidate


def scan(trivy, ref, attempts=2):
    """Fixable CRITICAL/HIGH vulnerability IDs in a local image."""
    try:
        return _scan(trivy, ref)
    except RuntimeError:
        if attempts <= 1:
            raise
        log(f'scan of {ref} failed, retrying once')   # e.g. a DB download hiccup
        return scan(trivy, ref, attempts - 1)


def _scan(trivy, ref):
    r = run(['docker', 'run', '--rm', '--entrypoint', 'trivy',
             '-v', '/var/run/docker.sock:/var/run/docker.sock',
             '-v', f'{TRIVY_CACHE_VOLUME}:/root/.cache/trivy',
             trivy, 'image', '--quiet', '--image-src', 'docker', '--scanners', 'vuln',
             '--severity', 'HIGH,CRITICAL', '--ignore-unfixed', '--format', 'json', ref])
    ids = {}
    for result in json.loads(r.stdout).get('Results') or []:
        for v in result.get('Vulnerabilities') or []:
            ids[v['VulnerabilityID']] = v.get('Severity')
    return ids


def describe(ids):
    crit = sum(1 for s in ids.values() if s == 'CRITICAL')
    return f'{crit} CRITICAL + {len(ids) - crit} HIGH'


# --- repo edits ----------------------------------------------------------------

def tag_files(tag):
    """Manifests naming this tag (as a full ref or a Helm `tag:` value)."""
    r = git('grep', '-l', '-F', tag, '--', '*.yaml', ':!trivy/patched-images.yaml', check=False)
    return [f for f in r.stdout.split() if f]


def image_repo(ref):
    """'127.0.0.1:30500/tailscale:v1' -> 'tailscale' (the path, no registry or tag)."""
    return ref[len(PULL_REG) + 1:].rsplit(':', 1)[0] if ref.startswith(PULL_REG + '/') \
        else ref.rsplit(':', 1)[0]


def _scan_mapping(lines, i):
    """`repository:` in line i's mapping: search up until the mapping starts, then down."""
    indent = len(lines[i]) - len(lines[i].lstrip(' -'))
    for rng in (range(i - 1, -1, -1), range(i + 1, len(lines))):
        for j in rng:
            s = lines[j]
            if not s.strip() or s.lstrip().startswith('#'):
                continue
            ind = len(s) - len(s.lstrip(' -'))
            if ind < indent:
                break
            m = re.match(r'^\s*(?:-\s*)?repository:\s*["\']?([^"\'\s#]+)', s)
            if ind == indent and m:
                return m.group(1)
    return None


def retag(files, old, new, repo):
    # Only `image:`/`tag:` values: a comment naming the old tag is history. Two forks
    # can share a tag (k8s-operator and tailscale were both v1.106.4-patched in
    # tailscale/helmrelease.yaml, tm a5376c80), so a value is only this fork's if its
    # `image:` names the repo, or its Helm `tag:` sits beside a matching `repository:`.
    value = re.compile(r'(?<=[:\s"\'])' + re.escape(old) + r'(?=["\'\s]|$)')
    image_key = re.compile(r'^\s*(?:-\s*)?image:')
    tag_key = re.compile(r'^\s*(?:-\s*)?tag:')
    in_image = re.compile(r'(?:^|[/\s"\'])' + re.escape(repo) + ':' + re.escape(old) + r'(?=["\'\s]|$)')
    changed = []
    for f in files:
        path = os.path.join(CLONE, f)
        lines = open(path).read().split('\n')
        n = 0
        for i, line in enumerate(lines):
            if image_key.match(line):
                if not in_image.search(line.split(':', 1)[1]):
                    continue
            elif tag_key.match(line):
                sib = _scan_mapping(lines, i)
                if sib is not None and sib != repo and not sib.endswith('/' + repo):
                    continue
            else:
                continue
            lines[i], k = value.subn(new, line)
            n += k
        if n:
            open(path, 'w').write('\n'.join(lines))
            changed.append(f)
    return changed


# Docs that quote a fork's current ref. A full-ref string replace: older tags cited as
# history don't match, and leaving these stale made the fleet audit flag them (tm c2ec456e).
DOC_FILES = ('CLAUDE.md', 'RUNBOOK.md')


def retag_docs(old_ref, new_ref):
    changed = []
    for f in DOC_FILES:
        path = os.path.join(CLONE, f)
        if not os.path.exists(path):
            continue
        text = open(path).read()
        if old_ref in text:
            open(path, 'w').write(text.replace(old_ref, new_ref))
            changed.append(f)
    return changed


def update_entry(old_ref, new_ref, note):
    path = os.path.join(CLONE, 'trivy/patched-images.yaml')
    text = open(path).read()
    start = text.index(f'patched_image: {old_ref}\n')
    start = text.rindex('\n- workload:', 0, start) + 1
    end = text.find('\n- workload:', start)
    end = len(text) if end == -1 else end + 1
    block = text[start:end]
    block = block.replace(f'patched_image: {old_ref}\n', f'patched_image: {new_ref}\n')
    block = re.sub(r'(?m)^  patched_date: .*$', f'  patched_date: "{TODAY}"', block)
    block = re.sub(r'(?m)^  auto_refreshed: .*\n', '', block)
    block = re.sub(r'(?m)^(  patched_date: .*\n)', lambda m: m.group(1) + f'  auto_refreshed: "{note}"\n', block, count=1)
    open(path, 'w').write(text[:start] + block + text[end:])


def sync_clone():
    if not os.path.isdir(os.path.join(CLONE, '.git')):
        os.makedirs(os.path.dirname(CLONE), exist_ok=True)
        run(['git', 'clone', '-q', REPO_URL, CLONE])
    git('fetch', '-q', 'origin', 'main')
    git('checkout', '-q', '-B', 'main', 'origin/main')
    git('reset', '-q', '--hard', 'origin/main')
    git('clean', '-qfd')


def commit_and_push(message):
    if DRY_RUN:
        log('DRY_RUN commit:\n' + message)
        log(git('diff', '--stat').stdout)
        git('reset', '-q', '--hard', 'origin/main')
        return False
    git('add', '-A')
    git('commit', '-q', '-m', message)
    for attempt in range(4):
        if git('push', '-q', 'origin', 'HEAD:main', check=False).returncode == 0:
            return True
        time.sleep(5 * 2 ** attempt)
        git('pull', '-q', '--rebase', 'origin', 'main')
    raise RuntimeError('git push to main failed 4 times')


# --- rollout check -------------------------------------------------------------

def running_pods(ref):
    """Running pods with a container (not init) on this image: ns/name -> ready."""
    pods = json.loads(run(['kubectl', 'get', 'pods', '-A', '-o', 'json']).stdout)['items']
    out = {}
    for p in pods:
        if p['status'].get('phase') != 'Running':
            continue
        if any(o.get('kind') == 'Job' for o in p['metadata'].get('ownerReferences', [])):
            continue   # a CronJob run: no rollout to wait for
        images = [c['image'] for c in p['spec'].get('containers', [])]
        if ref in images:
            ready = all(s.get('ready') for s in p['status'].get('containerStatuses', []))
            out[f"{p['metadata']['namespace']}/{p['metadata']['name']}"] = ready
    return out


def wait_for_rollouts(done):
    """done: list of dicts with old_ref/new_ref/expected. Returns failures."""
    pending = [d for d in done if d['expected']]
    deadline = time.time() + ROLLOUT_TIMEOUT
    while pending and time.time() < deadline:
        time.sleep(60)
        still = []
        for d in pending:
            old, new = running_pods(d['old_ref']), running_pods(d['new_ref'])
            if old or not new or not all(new.values()):
                still.append(d)
            else:
                log(f'{d["name"]}: {len(new)} pod(s) Ready on {d["new_tag"]}')
        pending = still
    return pending


# --- main ----------------------------------------------------------------------

def refresh(entries, tasks, trivy):
    kept = []
    for e in entries:
        ref = e['patched_image']
        name = ref[len(PULL_REG) + 1:].rsplit(':', 1)[0]
        tag = ref.rsplit(':', 1)[1]
        task = task_for(ref, tasks)
        tagged = new_tag(tag)
        if not tagged:
            summary['skipped'].append(f'{name}: tag {tag} has no recognised scheme')
            continue
        try:
            run(['docker', 'pull', '-q', push_ref(ref)])
            run(['docker', 'tag', push_ref(ref), ref])
            before = scan(trivy, ref)
            if not before:
                summary['clean'].append(name)
                if task:
                    release(task, 'deployed tag scans clean on the Mac; left for the next weekly scan', ref)
                continue
            new_ref = f'{PULL_REG}/{name}:{tagged}'
            log(f'{name}: {describe(before)} on {tag}; building {tagged}')
            recipe = os.path.join(CLONE, e['build_recipe'])
            run(['docker', 'build', '-q', '--pull', '--no-cache', '--platform', 'linux/arm64',
                 '-t', push_ref(new_ref), '-f', recipe, os.path.dirname(recipe)])
            run(['docker', 'tag', push_ref(new_ref), new_ref])
            after = scan(trivy, new_ref)
            log(f'{name}: {describe(after)} on {tagged}')
        except Exception as ex:
            msg = str(ex).splitlines()[-1][:300] if str(ex) else type(ex).__name__
            log(f'{name}: FAILED: {ex}')
            summary['failed'].append(f'{name}: build or scan failed')
            title = f'Auto-refresh of {ref} failed'
            if task:
                release(task, f'rebuild failed, needs an agent: {msg}', ref)
            elif not any(t['text'].startswith(title) for t in tasks):
                tm_create(f'{title} !2 #~upgrade +cli.claude-code.k8s <{SOURCE}\n'
                          f'* Recipe: {e["build_recipe"]}\n* Error: {msg}\n'
                          f'* Log: ~/Library/Logs/patched-refresh/')
            continue
        fixed = sorted(set(before) - set(after))
        if len(after) >= len(before):
            summary['no_gain'].append(f'{name}: {describe(before)}, rebuild {describe(after)}')
            run(['docker', 'rmi', push_ref(new_ref), new_ref], check=False)
            if task:
                release(task, f'rebuilt the recipe against a fresh base: {describe(before)} -> '
                              f'{describe(after)}, no better, not deployed. The rest needs '
                              f'dependency, recipe or upstream work.', ref)
            continue
        kept.append({'entry': e, 'name': name, 'task': task, 'old_ref': ref, 'new_ref': new_ref,
                     'old_tag': tag, 'new_tag': tagged, 'before': before, 'after': after,
                     'fixed': fixed})
    return kept


def deploy(kept):
    if not NO_WAIT and not DRY_RUN:
        while COMMIT_NOT_AFTER < datetime.datetime.now().time() < COMMIT_NOT_BEFORE:
            if datetime.datetime.now().time() < datetime.time(12, 0):
                for k in kept:
                    k['too_late'] = True
                    summary['failed'].append(f'{k["name"]}: built, but too late to deploy in the window')
                    if k['task']:
                        release(k['task'], f'rebuilt as {k["new_tag"]} ({describe(k["before"])} -> '
                                           f'{describe(k["after"])}) but too late to deploy before 02:00; '
                                           f'next week\'s refresh will retry', k['old_ref'])
                return []
            time.sleep(30)
    sync_clone()
    # main may have moved while we built (an agent dropped or rebased a fork, e.g. the
    # curl fork on 2026-12-14, tm ff98404e): skip any fork whose entry is gone, don't crash.
    current = {e.get('patched_image') for e in
               yaml.safe_load(open(os.path.join(CLONE, 'trivy/patched-images.yaml'))) or []}
    for k in [k for k in kept if k['old_ref'] not in current]:
        kept.remove(k)
        k['dropped'] = True
        summary['skipped'].append(f'{k["name"]}: {k["old_ref"]} changed on main during the run, not deployed')
        run(['docker', 'rmi', push_ref(k['new_ref']), k['new_ref']], check=False)
        if k['task']:
            release(k['task'], f'{k["old_ref"]} changed on main while this run was building; '
                               f'the rebuild {k["new_tag"]} was not deployed', k['old_ref'])
    if not kept:
        return []
    lines = []
    for k in kept:
        if not DRY_RUN:
            docker_push(push_ref(k['new_ref']))
        files = tag_files(k['old_tag'])
        changed = retag(files, k['old_tag'], k['new_tag'], image_repo(k['old_ref']))
        if not changed:
            raise RuntimeError(f'no manifest references {k["old_tag"]} for {k["name"]}')
        note = f'{TODAY}: rebuilt by patched-refresh, {describe(k["before"])} -> {describe(k["after"])}'
        update_entry(k['old_ref'], k['new_ref'], note)
        changed += retag_docs(k['old_ref'], k['new_ref'])
        k['files'] = changed
        k['expected'] = running_pods(k['old_ref'])
        lines.append(f'- {k["name"]}: {k["old_tag"]} -> {k["new_tag"]}, '
                     f'{describe(k["before"])} -> {describe(k["after"])} ({", ".join(changed)})')
    names = ', '.join(k['name'] for k in kept)
    message = (f'patched images: weekly refresh of {names}\n\n'
               f'Same recipes rebuilt against fresh bases by trivy/patched-images/refresh.py,\n'
               f'kept only where the rebuild scans cleaner:\n' + '\n'.join(lines) +
               f'\n\nDeploy-Note: security updates for {names}\n')
    if not commit_and_push(message):
        return []
    log('pushed; waiting for rollouts')
    return wait_for_rollouts(kept)


def revert(failed):
    sync_clone()
    for k in failed:
        retag(k['files'], k['new_tag'], k['old_tag'], image_repo(k['old_ref']))
        retag_docs(k['new_ref'], k['old_ref'])
        update_entry(k['new_ref'], k['old_ref'],
                     f'{TODAY}: refresh to {k["new_tag"]} did not roll out, reverted')
    names = ', '.join(k['name'] for k in failed)
    commit_and_push(f'patched images: revert refresh of {names}\n\n'
                    f'The new tags did not come up Ready within {ROLLOUT_TIMEOUT // 60} minutes.\n\n'
                    f'Deploy-Note: reverted the security refresh of {names}, it did not start\n')


def main():
    os.makedirs(os.path.dirname(CLONE), exist_ok=True)
    sync_clone()
    entries = yaml.safe_load(open(os.path.join(CLONE, 'trivy/patched-images.yaml'))) or []
    scanner = next(e['patched_image'] for e in entries if e.get('workload') == 'monitoring/CronJob/cve-scanner')
    trivy = push_ref(scanner)
    run(['docker', 'pull', '-q', trivy])
    entries = [e for e in entries
               if e.get('strategy') == 'frozen-rebuild' and e.get('build_recipe')
               and e.get('auto_refresh', True) and str(e.get('patched_image', '')).startswith(PULL_REG + '/')
               and (not ONLY or e['patched_image'][len(PULL_REG) + 1:].rsplit(':', 1)[0] in ONLY)]
    for e in yaml.safe_load(open(os.path.join(CLONE, 'trivy/patched-images.yaml'))) or []:
        if e.get('auto_refresh') is False:
            summary['skipped'].append(f'{e["patched_image"]}: auto_refresh: false')

    tasks = tm_tasks()
    for e in entries:   # claim first, so no agent starts one while this runs
        t = task_for(e['patched_image'], tasks)
        if t is not None and t['id'] not in claimed:
            claimed[t['id']] = t
            tm_update(t, 'started')
    log(f'{len(entries)} patched image(s) to check, {len(claimed)} open task(s) claimed')

    kept = refresh(entries, tasks, trivy)
    failed = deploy(kept) if kept else []
    for k in kept:
        if DRY_RUN:
            summary['refreshed'].append(f'{k["name"]} (dry run): {describe(k["before"])} -> {describe(k["after"])}')
            continue
        if k in failed or k.get('too_late'):
            continue
        summary['refreshed'].append(f'{k["name"]} {k["new_tag"]}: {describe(k["before"])} -> {describe(k["after"])}')
        if k['task']:
            state = 'running and Ready' if k['expected'] else 'committed (no long-running pods to check)'
            note = (f'rebuilt as {k["new_tag"]} ({describe(k["before"])} -> {describe(k["after"])}), '
                    f'{state}. Fixed: {", ".join(k["fixed"][:15])}')
            if k['after']:
                release(k['task'], note + '. The residual needs dependency, recipe or upstream work.',
                        k['old_ref'])
            else:
                finish(k['task'], note, k['old_ref'])
    if failed:
        revert(failed)
        for k in failed:
            summary['failed'].append(f'{k["name"]}: {k["new_tag"]} did not roll out, reverted')
            tm_create(f'Auto-refresh of {k["old_ref"]} to {k["new_tag"]} did not roll out, reverted '
                      f'!1 #~health +cli.claude-code.k8s <{SOURCE}\n'
                      f'* Pods on {k["new_ref"]} were not all Ready within {ROLLOUT_TIMEOUT // 60} min, '
                      f'so the tag bump was reverted in git and Flux rolled back. Check the workloads '
                      f'({", ".join(k["files"])}) are healthy again, then find out why.\n'
                      f'* Log: ~/Library/Logs/patched-refresh/')
            if k['task']:
                release(k['task'], f'rebuild {k["new_tag"]} did not roll out and was reverted; see the '
                                   f'"did not roll out" task', k['old_ref'])
    settle_groups()
    for task in list(claimed.values()):   # never leave a task §started
        release(task, 'not refreshed this run (see the run log); back to the agents')
    run(['docker', 'image', 'prune', '-f'], check=False)
    report()


def report():
    labels = [('refreshed', '✅ Refreshed'), ('failed', '❌ Failed'),
              ('no_gain', '➖ Rebuilt, no better (left for agents)'), ('clean', '🟢 Already clean'),
              ('skipped', '⏭️ Skipped')]
    lines = ['**Patched image refresh**']
    for key, label in labels:
        if summary[key]:
            lines.append(f'\n{label} ({len(summary[key])}):')
            lines += [f'• {s}' for s in summary[key]] if key != 'clean' else [', '.join(summary[key])]
    discord('\n'.join(lines))
    print('REPORTED', flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        err = traceback.format_exc()
        log(err)
        for task in list(claimed.values()):
            release(task, 'refresh run crashed before finishing; back to the agents')
        try:
            tm_create(f'patched-refresh run crashed !1 #~health +cli.claude-code.k8s <{SOURCE}\n'
                      f'* {err.strip().splitlines()[-1][:300]}\n* Log: ~/Library/Logs/patched-refresh/')
            discord(f'❌ **Patched image refresh** crashed: {err.strip().splitlines()[-1][:300]}')
            print('REPORTED', flush=True)
        finally:
            sys.exit(1)
    sys.exit(1 if summary['failed'] else 0)
