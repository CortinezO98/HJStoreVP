FROM ghcr.io/nginx/nginx-unprivileged@sha256:b21a4fb0c5ab736b3f6f6f268d1b99880a1e5b3d45bab58791280ec317aaa25d
USER root
RUN set -eu; \
    apk info -v | grep '^nginx' | sort > /tmp/nginx-packages.before; \
    sha256sum /usr/sbin/nginx > /tmp/nginx-bin.before; \
    if [ -d /usr/lib/nginx/modules ]; then find -L /usr/lib/nginx/modules -type f -name '*.so' -exec sha256sum {} \; | sort >> /tmp/nginx-bin.before; fi; \
    printf '%s\n' 'https://dl-cdn.alpinelinux.org/alpine/v3.24/main' > /etc/apk/repositories && apk --repositories-file /etc/apk/repositories --repository https://nginx.org/packages/alpine/v3.24/main --no-cache upgrade; \
    apk info -v | grep '^nginx' | sort > /tmp/nginx-packages.after; \
    cmp /tmp/nginx-packages.before /tmp/nginx-packages.after; \
    sha256sum -c /tmp/nginx-bin.before; \
    rm -f /tmp/nginx-packages.before /tmp/nginx-packages.after /tmp/nginx-bin.before
USER 101
