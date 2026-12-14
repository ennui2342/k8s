# Rebased 2026-12-08 onto upstream 2026.12.1 (tm 55e37492 cve-scanner +
# 3638a40a reconcile-scanner). The 2026.11.3 fork's residual 1 CRITICAL +
# 35 HIGH were lang-pkgs (authlib, semver, go2rtc, ...); plain 2026.12.1
# already ships authlib/semver/go2rtc fixes. apk upgrade closes the Alpine
# 3.24.3 os-pkgs again (plain: 13 CRITICAL + 176 HIGH). New step: pip
# 26.2.2 -> 26.3, whose _vendor/ carries msgpack 1.2.4 and urllib3 2.8.0
# (26.2.2 vendored msgpack 1.1.2 / urllib3 2.7.0: 4 HIGH). HA installs
# integration requirements with uv, not pip; HA pins uv, not pip. Residual
# (oauthlib 3.3.1 -> 4.0 major, pip's vendored setuptools 70.3.0, tempio
# gobinary) see trivy/patched-images.yaml.
# Changelog 2026.11.3 -> 2026.12.1 reviewed (release notes "Backward-
# incompatible changes", https://www.home-assistant.io/blog/2026/12/02/release-202612/):
# - Tuya empty unit -> no unit: only tuya entity is light.reading_light;
#   no empty-unit rows in statistics_meta.
# - ESPHome timers move to timer list entity: no assist_satellite entities.
# - Utility Meter 28-day offset migration: no utility_meter entries.
# - Recorder URL-decoding of db name: no recorder db_url (default SQLite).
# - Custom-integration flows returning plain string types now TypeError:
#   grep of custom_components (foxess_modbus 1.16.0, frigate 5.15.7,
#   octopus_energy 19.3.0, solcast_solar 4.6.4, waste_collection_schedule
#   2.36.0) found none.
# - Everything else (AccuWeather, AprilAire, Bitcoin, BSB-LAN, Crownstone,
#   Fitbit, HomeKit Device, Matter, UniFi, Z-Wave, ZHA, ...) not configured.
# Older rebase history: git log of this file and patched-images.yaml.
# NOTE: base image's Config.User is empty (defaults to root), so `USER root`
# below is a no-op but kept for parity with the established recipe pattern.
# tempio rebuild (2026-12-14, tm fff77d05): the base image's /usr/bin/tempio
# (home-assistant/tempio 2026.07.0, Go 1.26.5, x/crypto v0.31.0) carried 23
# HIGH. Same source (tag 2026.07.0; upstream HEAD has no .go changes since,
# only dep bumps), built with upstream's own command (CGO_ENABLED=0,
# -ldflags "-s -w -X main.TempioVersion=...") on current Go, with
# golang.org/x/crypto pinned to v0.55.0. Drop this stage once the base image
# ships a tempio built on Go >= 1.27.3 and x/crypto >= 0.55.0.
FROM golang:1.27-alpine AS tempio
RUN apk add --no-cache git \
 && git clone --depth 1 --branch 2026.07.0 https://github.com/home-assistant/tempio /src
WORKDIR /src
RUN go get golang.org/x/crypto@v0.55.0 && go mod tidy \
 && CGO_ENABLED=0 go build -trimpath -ldflags="-s -w -X main.TempioVersion=2026.07.0" -o /tempio

FROM homeassistant/home-assistant:2026.12.1
USER root
COPY --from=tempio /tempio /usr/bin/tempio
RUN apk update && apk upgrade --no-cache \
 && python3 -m pip install --no-cache-dir --upgrade "pip==26.3"
