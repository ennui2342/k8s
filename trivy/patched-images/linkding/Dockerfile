# Patch built 2026-07-31 (task e93d4061-502c-4132-8775-82ef55c3e5a7).
# Rebased 2026-08-11 (task 54fb10ac-2d5c-4373-8d21-725e614135c7) from
# sissbruecker/linkding:1.45.0 onto sissbruecker/linkding:1.46.0 — plain 1.46.0 upstream
# improved to 0 CRITICAL + 1 HIGH (from 1.45.0's 10 CRITICAL + 521 HIGH) but wasn't fully
# clean, so the apt dist-upgrade patch strategy continues on the newer base. Changelog
# 1.45.0->1.46.0 reviewed (CHANGELOG.md + GitHub compare): no breaking changes, only new
# features (bundle filtering, tag deletion API, sort-by-modified, RSS feed filtering,
# session duration config) and bug/dependency fixes — nothing touches this deployment's
# LD_CSRF_TRUSTED_ORIGINS/LD_SUPERUSER_* env vars or requires a config edit.
# Rebased again 2026-08-25 (task 697c57ea-f21e-45b5-93ca-acd2f22cede1) from
# sissbruecker/linkding:1.46.0 onto sissbruecker/linkding:1.46.2 — plain 1.46.2 upstream
# improved to 0 CRITICAL + 39 HIGH (from 1.46.0's 0 CRITICAL + 1 HIGH residual libcap2
# CVE-2026-4878 — that single CVE apparently regressed into a broader Debian 13.1 os-pkgs
# set of 39 HIGH util-linux/libblkid/libmount/libuuid CVEs, e.g. CVE-2026-53612 through
# CVE-2026-53615, by the time this rebase happened) but still wasn't fully clean. Changelog
# 1.46.0->1.46.1->1.46.2 reviewed (CHANGELOG.md + GitHub compare v1.46.0...v1.46.2): no
# breaking changes — 1.46.1 was a CI/build-tooling fix only (singlefile snapshots on old
# node, PR #1445, doesn't affect the runtime image); 1.46.2 added two small UI fixes (tag
# hash CSS rendering PR #1447, tag management bookmarks-page link fix PR #1452) plus a
# django 6.0.6->6.0.7 and sqlparse 0.5.5->0.6.0 dependency bump. Nothing touches this
# deployment's LD_CSRF_TRUSTED_ORIGINS/LD_SUPERUSER_* env vars or requires a config edit.
# The image's own apt sources already include the trixie-security component, so a plain
# dist-upgrade of already-installed packages picks up every published security fix rather
# than a hand-maintained package list. linkding itself (the Python/Django app) is unchanged
# by this Dockerfile — only the OS package layer is patched.
# Refreshed 2026-12-01 (task f9ccf86c-f72d-49cd-9458-eccacfc39c0f): Debian 13.6 point
# release backlog (9 CRITICAL + 332 HIGH fixable) cleared by the same dist-upgrade. Build
# with --no-cache, or Docker reuses the old apt layer and nothing changes. Upstream 1.47.0
# ships the identical stale Debian layer and the same Python findings, so no rebase.
# Also bumps four of the app venv's Python libs, patch/minor only, to clear both CRITICALs
# and 10 of 14 HIGH: PyJWT 2.13.0->2.14.0 (used only by mozilla-django-oidc; OIDC is off
# here), certifi (CA bundle data), Django 6.0.7->6.0.8 (patch), urllib3 2.7.0->2.8.0.
# Deliberately NOT bumped (residual 4 HIGH): djangorestframework 3.16.1->3.18.2 (two minors,
# linkding's REST API is built on it) and soupsieve 2.8.4->3.x/4.x (major). Left to upstream.
# Refreshed 2026-12-09 (task 6b968f31-9288-4ccd-a09c-fd80551498fa): same recipe, --pull
# --no-cache, picks up openssl 3.5.10, libc6 deb13u6, linux-libc-dev 6.12.121. Residual is
# still the same 5 Python HIGH (djangorestframework, soupsieve), left to upstream.
# DRF bump 2026-12-12 (task 324a83d8): djangorestframework 3.16.1->3.18.2 added to the pip
# pins (CVE-2026-114136/114137/114138; 114137 is improper-token unauthorized access and
# linkding's REST API uses DRF token auth). linkding's full test suite (1300 tests, incl. the
# REST API ones) passes in the built image. Residual 2 HIGH: soupsieve only (major bump).
# Refreshed 2026-12-14 (task b50a2eaa): Django 6.0.8->6.0.11 (patch; CVE-2026-132092
# CRITICAL, CVE-2026-124827 HIGH) and soupsieve 2.8.4->4.0.0 (CVE-2026-126190/126191).
# soupsieve is a major bump but is only reached through BeautifulSoup's .select()/
# select_one(), which linkding's runtime code never calls (only its tests do); bs4 4.14.3
# pins just soupsieve>=1.6.1. 1297/1300 linkding tests pass; the 3 *_with_turbo_* action-view
# tests fail only because soupsieve 4 changes how their test-helper select_one() matches.
# Container smoke test ok. Residual 0 CRITICAL + 0 HIGH.
FROM sissbruecker/linkding:1.46.2
RUN apt-get update \
    && apt-get -y --only-upgrade dist-upgrade \
    && rm -rf /var/lib/apt/lists/*
RUN /usr/local/bin/pip --python /etc/linkding/.venv/bin/python install --no-cache-dir --no-deps \
        "PyJWT==2.14.0" "certifi==2026.10.18" "Django==6.0.11" "urllib3==2.8.0" \
        "soupsieve==4.0.0" \
        "djangorestframework==3.18.2"
