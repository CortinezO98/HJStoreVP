FROM docker.io/library/redis@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe
RUN set -eu; printf '%s\n' 'https://dl-cdn.alpinelinux.org/alpine/v3.22/main' > /etc/apk/repositories && apk --repositories-file /etc/apk/repositories --no-cache upgrade
