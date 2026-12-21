# Patched wallabag 2.6.19, built 2026-12-01 (tm 2b66e615, cve-scanner).
#
# wallabag/wallabag:2.6.19 is the newest stable (2.7.0 is still alpha) and scans
# (trivy 0.76.0, arm64, --ignore-unfixed CRITICAL,HIGH, unique CVEs) at 7 CRITICAL + 31 HIGH:
#   - Alpine 3.24.4 packages: libxml2 2.13.9-r3 (6 HIGH), libssl3/libcrypto3 3.5.9-r0
#   - wallabag 2.6's vendored PHP deps (composer): twig 3.11.3, Symfony 4.4/5.x components,
#     guzzle 5, otphp 10.
#
# This image fixes what can be fixed without changing wallabag's own code:
#   1. apk upgrade (libxml2 -r5, openssl 3.5.10, nginx, libexpat, zlib ...).
#      nginx's config is untouched: apk writes the new defaults as *.apk-new.
#   2. symfony/cache and symfony/http-client 5.4.46/5.4.49 -> 5.4.57 (patch releases,
#      no dependency changes, no platform change).
# Result: 7 CRITICAL + 21 HIGH, all in vendored composer deps.
#
# Deliberately NOT done: twig/twig -> 3.31 (would clear 6 CRITICAL + 3 HIGH). Tried
# 2026-12-01 (-20261201 tag, live for ~5 minutes): twig >= 3.15 breaks Symfony 4.4's
# twig-bridge (TranslationDefaultDomainNodeVisitor::setNode on an EmptyNode ->
# "EmptyNode cannot have children", any template using trans_default_domain), found by
# `bin/console lint:twig templates/`. The twig fixes need >= 3.26, so they wait for
# wallabag 2.7 (Symfony 6.4), tm a9e71dfc. Always run lint:twig when touching vendor/.
#
# Verified on a copy of the live data dir, side by side with plain 2.6.19: lint:twig and
# lint:yaml OK; login, every list/tag/config/import/developer/users/about page, entry
# view/edit, search, password change/reset pages, EPUB/PDF/CSV/JSON export returned
# byte-identical pages; new-entry works; no new errors.
#
#   3. /usr/bin/envsubst (a8m/envsubst v1.4.3, used by the entrypoint) recompiled on the
#      current golang:1.27-alpine: upstream's copy is frozen at whatever Go its image was
#      built with (go1.27.4 on 2.6.19, 5 HIGH stdlib CVEs fixed in 1.27.5; tm 32f67156).
#      Same module version and flags (CGO_ENABLED=0, -ldflags "-s -w"); floating Go base
#      on purpose, so the weekly refresh picks up Go patch releases.
#
# Revert to plain upstream once wallabag ships a release past these (2.7.x stable);
# see trivy/patched-images.yaml.
FROM golang:1.27-alpine AS envsubst
RUN CGO_ENABLED=0 go install -ldflags="-s -w" github.com/a8m/envsubst/cmd/envsubst@v1.4.3

FROM wallabag/wallabag:2.6.19
RUN apk upgrade --no-cache
COPY --from=envsubst /go/bin/envsubst /usr/bin/envsubst
WORKDIR /var/www/wallabag
RUN export COMPOSER_ALLOW_SUPERUSER=1 \
 && composer update symfony/http-client symfony/cache --no-dev --no-scripts --no-interaction --prefer-dist -o \
 && chown -R nobody:nobody vendor composer.lock
