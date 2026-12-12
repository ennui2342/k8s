# modpoll 1.6.2 fork. Upstream topmaker/modpoll:1.6.2 is a Debian 12 python:3.12
# image with modpoll installed editable (/app, modpoll.pth) by Poetry, which is
# left in the image along with its whole toolchain.
#
# 1. Debian security updates (dist-upgrade on the same base).
# 2. Python: remove Poetry and the packages only it uses (build-time only; modpoll's
#    runtime deps are paho-mqtt, pymodbus, prettytable, requests), and bump
#    requests' urllib3/certifi to fixed releases (urllib3 stays <3 for requests 2.32).
#
# History: 2026-05-19 first fork (openssl/libpam). 2026-12-01 (tm 90ede2bd) rebuilt
# with step 2 added: gnutls/krb5/pam/pcre2/apt etc. in the OS layer plus the
# poetry/virtualenv/dulwich/cryptography/msgpack/urllib3/certifi Python findings.
# 2026-12-12 (tm 2f7fa180) rebased onto upstream 1.6.2: same recipe (1.6.2 ships the
# same Poetry toolchain and the same runtime dep versions).
FROM topmaker/modpoll:1.6.2
RUN apt-get update \
    && apt-get -y --only-upgrade dist-upgrade \
    && rm -rf /var/lib/apt/lists/*
RUN pip uninstall -y poetry poetry-plugin-export poetry-core virtualenv dulwich \
        cachecontrol msgpack keyring secretstorage jeepney cryptography cffi pycparser \
        cleo crashtest rapidfuzz pkginfo requests-toolbelt shellingham tomlkit \
        trove-classifiers fastjsonschema installer build pyproject_hooks pexpect \
        ptyprocess jaraco.classes more-itertools distlib filelock platformdirs \
    && pip install --no-cache-dir --upgrade 'urllib3>=2.8.0,<3' 'certifi>=2026.10.18' \
    && pip check
