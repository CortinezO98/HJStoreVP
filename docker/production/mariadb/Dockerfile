FROM docker.io/library/alpine@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e
RUN set -eu; \
    printf '%s\n' 'https://dl-cdn.alpinelinux.org/alpine/v3.25/main' > /etc/apk/repositories; \
    apk --repositories-file /etc/apk/repositories --no-cache upgrade; \
    apk --repositories-file /etc/apk/repositories --no-cache add mariadb=11.8.10-r0 mariadb-client=11.8.10-r0 mariadb-backup=11.8.10-r0 tzdata ca-certificates; \
    test "$(id -u mysql)" = 101; test "$(id -g mysql)" = 102; \
    mkdir -p /var/lib/mysql /run/mysqld; \
    printf '%s\n' HJSTOREVP-VOLUME-SEED-V1 > /var/lib/mysql/.hjstorevp-volume-seed; \
    chown -R mysql:mysql /var/lib/mysql /run/mysqld; \
    chmod 700 /var/lib/mysql /run/mysqld; chmod 600 /var/lib/mysql/.hjstorevp-volume-seed
COPY entrypoint.sh /usr/local/bin/hjstorevp-mariadb-entrypoint.sh
COPY healthcheck.sh /usr/local/bin/healthcheck.sh
RUN chmod 0555 /usr/local/bin/hjstorevp-mariadb-entrypoint.sh /usr/local/bin/healthcheck.sh; \
    sh -n /usr/local/bin/hjstorevp-mariadb-entrypoint.sh; sh -n /usr/local/bin/healthcheck.sh
USER 101:102
EXPOSE 3306
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=5 CMD ["healthcheck.sh","--connect","--innodb_initialized"]
ENTRYPOINT ["/usr/local/bin/hjstorevp-mariadb-entrypoint.sh"]
CMD ["mariadbd"]
