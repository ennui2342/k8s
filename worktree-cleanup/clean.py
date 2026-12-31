#!/usr/bin/env python3
"""Remove this repo's finished worktrees and branches from the Mac (CLAUDE.md, GitOps Principle 8).

Run it at the end of every k8s session or run: `python3 worktree-cleanup/clean.py` (`--dry-run`
only prints). The weekly cleanup-sweep in the agents repo skips k8s, so nothing else does this.

A worktree goes only if its HEAD is in origin/main, it has nothing uncommitted or untracked, it
isn't `git worktree lock`ed, no Claude session is in it, and it has been idle for a day (a Remote
Control session makes one worktree per session, and can't remove the one it's running in). Its
branch goes with it, and so do session branches (PREFIXES) left with no worktree, once in
origin/main. Nothing is forced; anything kept is printed with the reason. Exits 1 if git refuses."""
import json
import os
import subprocess
import sys
import time

IDLE_S = 24 * 3600
PREFIXES = ("worktree-", "dispatch/", "claude/")
DRY = "--dry-run" in sys.argv


def run(*cmd, check=True):
    return subprocess.run(cmd, capture_output=True, text=True, check=check, timeout=120)


def git(*args, check=True):
    return run("git", *args, check=check)


def landed(ref):
    return git("merge-base", "--is-ancestor", ref, "origin/main", check=False).returncode == 0


def inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def idle_s(path):
    """Seconds since the last commit, checkout or top-level file change (not the index or git dir:
    a plain `git status` touches those)."""
    gitdir = git("-C", path, "rev-parse", "--absolute-git-dir").stdout.strip()
    paths = [path, os.path.join(gitdir, "logs", "HEAD")]
    paths += [e.path for e in os.scandir(path)]
    return time.time() - max(os.lstat(p).st_mtime for p in paths if os.path.lexists(p))


def main():
    git("fetch", "--quiet", "origin", "main")
    # Fails loud: without the session list, "no session is in it" can't be known.
    sessions = [s.get("cwd") or "/" for s in json.loads(run("claude", "agents", "--json").stdout)]
    failed = False

    def remove(label, *cmd):
        nonlocal failed
        if DRY:
            print(f"would remove {label}")
            return True
        r = git(*cmd, check=False)
        print(f"removed {label}" if r.returncode == 0 else f"FAILED {label}: {r.stderr.strip()}")
        failed |= r.returncode != 0
        return r.returncode == 0

    blocks = git("worktree", "list", "--porcelain").stdout.strip().split("\n\n")
    os.chdir(blocks[0].splitlines()[0].split(" ", 1)[1])  # the main folder, never a candidate
    checked_out = {"main"}
    for block in blocks[1:]:
        w = dict((line + " ").split(" ", 1) for line in block.splitlines())
        w = {k: v.strip() for k, v in w.items()}
        path, branch = w["worktree"], w.get("branch", "").removeprefix("refs/heads/")
        label = f"worktree {os.path.basename(path)} ({branch or 'detached'})"
        keep = []
        if not os.path.isdir(path):
            keep.append("folder missing, see `git worktree prune`")
        else:
            if "locked" in w:
                keep.append("locked")
            if not landed(w["HEAD"]):
                keep.append("not in origin/main")
            if git("-C", path, "status", "--porcelain").stdout:
                keep.append("uncommitted or untracked files")
            if any(inside(c, path) for c in sessions):
                keep.append("a Claude session is in it")
            if idle_s(path) < IDLE_S:
                keep.append("used in the last day")
        if keep:
            print(f"kept {label}: {', '.join(keep)}")
        elif remove(label, "worktree", "remove", path):
            continue  # its branch is now unused: handled below (a dry run lists it there too)
        checked_out.add(branch)

    for branch in git("for-each-ref", "--format=%(refname:short)", "refs/heads").stdout.split():
        if branch in checked_out:
            continue
        if not branch.startswith(PREFIXES):
            print(f"kept branch {branch}: no worktree, and not a session branch")
        elif not landed(branch):
            print(f"kept branch {branch}: not in origin/main")
        else:  # -D: -d compares with the local main or upstream, which can lag origin/main
            remove(f"branch {branch}", "branch", "-D", branch)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
