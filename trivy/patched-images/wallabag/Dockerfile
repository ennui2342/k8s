# Patched wallabag 2.6.19, built 2026-12-01 (tm 2b66e615, cve-scanner).
#
# wallabag/wallabag:2.6.19 is the newest stable (2.7.0 is still alpha) and scans
# (trivy 0.76.0, arm64, --ignore-unfixed CRITICAL,HIGH) at 7 CRITICAL + 31 HIGH:
#   - Alpine 3.24.4 packages: libxml2 2.13.9-r3 (6 HIGH), libssl3/libcrypto3 3.5.9-r0
#   - wallabag 2.6's vendored PHP deps (composer): twig 3.11.3 (6 CRITICAL + 3 HIGH),
#     symfony/cache 5.4.46, symfony/http-client 5.4.49, plus Symfony 4.4/5.x
#     components, guzzle 5 and otphp 10 that only wallabag 2.7 (Symfony 6.4) moves past.
#
# This image fixes what can be fixed without changing wallabag's own code:
#   1. apk upgrade (libxml2 -r5, openssl 3.5.10, nginx, libexpat, zlib ...).
#      nginx's config is untouched: apk writes the new defaults as *.apk-new.
#   2. twig/twig 3.11.3 -> 3.31.1 (same major; plus the symfony polyfills it pulls),
#      symfony/cache and symfony/http-client 5.4.x -> 5.4.57 (patch releases only,
#      no dependency changes).
# Result: 1 CRITICAL + 18 HIGH, all in the Symfony 4.4/5.x line, guzzle 5 and otphp.
#
# Why --ignore-platform-req=php: wallabag 2.6's composer.json pins config.platform.php
# to 7.4.29 (its lock has packages that formally cap PHP below 8.3, which upstream
# runs anyway), and twig >= 3.12 requires PHP >= 8.1. The real PHP is 8.3.37. The
# entrypoint runs `composer install` on every start, which re-checks the lock against
# that platform, so it gets the same flag (the sed below; the grep fails the build if
# upstream's entrypoint line changes). COMPOSER_IGNORE_PLATFORM_REQ isn't an option:
# the image's composer is 2.2 LTS, which predates it.
#
# Verified on a copy of the live data dir, side by side with plain 2.6.19: login, every
# list/tag/config/import/developer/users/about page, entry view/edit, search, EPUB/PDF/
# CSV/JSON export and a new-entry fetch returned byte-identical pages; no new errors.
#
# Revert to plain upstream once wallabag ships a release past these (2.7.x stable);
# see trivy/patched-images.yaml.
FROM wallabag/wallabag:2.6.19
RUN apk upgrade --no-cache
WORKDIR /var/www/wallabag
RUN export COMPOSER_ALLOW_SUPERUSER=1 \
 && composer update twig/twig --with-dependencies --ignore-platform-req=php --no-dev --no-scripts --no-interaction --prefer-dist \
 && composer update symfony/http-client symfony/cache --ignore-platform-req=php --no-dev --no-scripts --no-interaction --prefer-dist -o \
 && chown -R nobody:nobody vendor composer.lock \
 && sed -i 's#composer install --no-dev -o --prefer-dist#composer install --no-dev -o --prefer-dist --ignore-platform-req=php#' /entrypoint.sh \
 && grep -q 'ignore-platform-req=php' /entrypoint.sh
