# Injected into base Debian Dockerfiles for versions in DEBIAN_APT_ARCHIVE_VERSIONS.
# Placeholders filled from constants (archive.debian.org mirrors).
RUN set -eux; \
    mirror='{DEBIAN_APT_ARCHIVE_MIRROR}'; \
    security='{DEBIAN_APT_ARCHIVE_SECURITY_MIRROR}'; \
    for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.list; do \
      [ -f "$f" ] || continue; \
      sed -i \
        -e "s|https\?://deb.debian.org/debian-security|$security|g" \
        -e "s|https\?://security.debian.org/debian-security|$security|g" \
        -e "s|https\?://security.debian.org|$security|g" \
        -e "s|https\?://deb.debian.org/debian|$mirror|g" \
        "$f"; \
    done; \
    printf 'Acquire::Check-Valid-Until "false";\n' > /etc/apt/apt.conf.d/99odpm-archive
