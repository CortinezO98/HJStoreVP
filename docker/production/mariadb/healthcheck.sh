#!/bin/sh
set -eu
[ "$#" -eq 2 ] && [ "$1" = --connect ] && [ "$2" = --innodb_initialized ] || exit 1
[ -f /var/lib/mysql/.hjstorevp-mariadb-11.8-initialized ] || exit 1
count=$(mariadb --no-defaults --protocol=socket --socket=/run/mysqld/mysqld.sock \
    --user=mysql --connect-timeout=2 --batch --skip-column-names \
    -e "SELECT COUNT(*) FROM information_schema.ENGINES WHERE ENGINE='InnoDB' AND SUPPORT IN ('YES','DEFAULT')" 2>/dev/null)
[ "$count" = 1 ]
