#!/bin/sh
# HJStoreVP: initialize only an empty, explicitly owned MariaDB 11.8 data volume.
set -eu
umask 077
export LC_ALL=C HOME=/tmp TMPDIR=/tmp
DATA=/var/lib/mysql
RUN=/run/mysqld
SOCKET=$RUN/mysqld.sock
MARKER=$DATA/.hjstorevp-mariadb-11.8-initialized
SEED=$DATA/.hjstorevp-volume-seed
BOOTLOG=/tmp/hj-mariadb-bootstrap.log
SQLLOG=/tmp/hj-mariadb-bootstrap-sql.log
pid=
die() {
    printf '%s\n' "HJSTORE_DB_ERROR=$1" >&2
    for f in "$BOOTLOG" "$SQLLOG"; do
        [ -f "$f" ] || continue
        for candidate in 'permission denied' 'read-only file system' 'unknown variable' 'unknown option' 'access denied' 'no space left' 'not found' 'syntax error'; do
            if grep -qiF "$candidate" "$f"; then
                printf 'HJSTORE_DB_DIAG=%s\n' "$(printf '%s' "$candidate" | tr 'a-z ' 'A-Z_')" >&2
            fi
        done
        grep -oE 'ERROR [0-9]{4}' "$f" 2>/dev/null | sort -u | while read -r _ code; do
            printf 'HJSTORE_DB_SQL_ERROR=%s\n' "$code" >&2
        done
    done
    exit 1
}
cleanup() {
    if [ -n "$pid" ]; then kill -TERM "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
    rm -f "$BOOTLOG" "$SQLLOG"
}
trap cleanup EXIT
trap 'exit 143' TERM INT
[ "$#" -eq 1 ] && [ "$1" = mariadbd ] || die UNSUPPORTED_COMMAND
[ "$(id -u)" = 101 ] && [ "$(id -g)" = 102 ] || die NONROOT_UID_GID_REQUIRED
[ -d "$DATA" ] && [ -w "$DATA" ] && [ -d "$RUN" ] && [ -w "$RUN" ] && [ -w /tmp ] || die VOLUME_OR_RUNTIME_NOT_WRITABLE
[ ! -L "$DATA" ] && [ ! -L "$RUN" ] || die UNSUPPORTED_SYMLINK
# Never upgrade or initialize a pre-existing foreign datadir.
if [ -f "$MARKER" ] && [ ! -L "$MARKER" ]; then
    [ "$(cat "$MARKER")" = 'HJSTOREVP-MARIADB-11.8-INIT-V1' ] && [ -d "$DATA/mysql" ] || die INVALID_INITIALIZATION_MARKER
    printf '%s\n' HJSTORE_DB_REUSE_INITIALIZED_VOLUME
else
    [ ! -e "$MARKER" ] && [ ! -L "$MARKER" ] || die INVALID_INITIALIZATION_MARKER
    [ -z "$(find "$DATA" -mindepth 1 -maxdepth 1 ! -name .hjstorevp-volume-seed -print)" ] || die FOREIGN_OR_PARTIAL_DATADIR
    if [ -e "$SEED" ]; then
        [ -f "$SEED" ] && [ ! -L "$SEED" ] && [ "$(cat "$SEED")" = HJSTOREVP-VOLUME-SEED-V1 ] || die INVALID_VOLUME_SEED
    fi
    read_secret() {
        direct=$1; file=$2
        if [ -n "$file" ]; then
            [ -z "$direct" ] && [ -f "$file" ] && [ -r "$file" ] || return 1
            file_value=$(cat "$file") || return 1
            printf '%s' "$file_value"
        else
            [ -n "$direct" ] || return 1
            printf '%s' "$direct"
        fi
    }
    valid_password() {
        # LC_ALL=C: explicit byte count and ASCII bounds, no libc regex repeat limit.
        n=${#1}
        [ "$n" -ge 32 ] && [ "$n" -le 512 ] || return 1
        printf '%s' "$1" | od -An -v -tu1 | awk -v expected="$n" '
            { for (i=1; i<=NF; i++) { count++; if ($i<32 || $i>126) bad=1 } }
            END { exit (bad || count != expected) ? 1 : 0 }
        '
    }
    valid_identifier() { printf '%s\n' "$1" | grep -Eq '^[A-Za-z][A-Za-z0-9_]{0,47}$' && [ "$(printf '%s' "$1" | wc -l | tr -d ' ')" = 0 ]; }
    ROOT=$(read_secret "${MYSQL_ROOT_PASSWORD-}" "${MYSQL_ROOT_PASSWORD_FILE-}" && printf '.') || die ROOT_PASSWORD_MISSING_OR_AMBIGUOUS
    PASSWORD=$(read_secret "${MYSQL_PASSWORD-}" "${MYSQL_PASSWORD_FILE-}" && printf '.') || die APP_PASSWORD_MISSING_OR_AMBIGUOUS
    ROOT=${ROOT%.}; PASSWORD=${PASSWORD%.}
    DB=${MYSQL_DATABASE-}; ACCOUNT=${MYSQL_USER-}
    valid_identifier "$DB" && valid_identifier "$ACCOUNT" || die INVALID_DB_OR_USER
    case "$(printf '%s' "$DB" | tr A-Z a-z)" in mysql|information_schema|performance_schema|sys|test) die RESERVED_DB;; esac
    case "$(printf '%s' "$ACCOUNT" | tr A-Z a-z)" in root|mysql|mariadb.sys|healthcheck) die RESERVED_USER;; esac
    valid_password "$ROOT" || die ROOT_PASSWORD_POLICY
    valid_password "$PASSWORD" || die APP_PASSWORD_POLICY
    [ "$ROOT" != "$PASSWORD" ] || die PASSWORDS_MUST_DIFFER
    unset MYSQL_ROOT_PASSWORD MYSQL_PASSWORD MYSQL_ROOT_PASSWORD_FILE MYSQL_PASSWORD_FILE
    if [ -f "$SEED" ]; then rm -f "$SEED"; fi
    printf '%s\n' HJSTORE_DB_INITIALIZING_EMPTY_VOLUME
    printf '%s\n' HJSTORE_DB_STAGE=INSTALL_DB
    mariadb-install-db --no-defaults --datadir="$DATA" --auth-root-authentication-method=socket \
        --auth-root-socket-user=mysql --skip-test-db --tmpdir=/tmp >"$BOOTLOG" 2>&1 || die INSTALL_DB_FAILED
    printf '%s\n' HJSTORE_DB_STAGE=BOOTSTRAP_SERVER
    mariadbd --no-defaults --datadir="$DATA" --socket="$SOCKET" --pid-file="$RUN/mysqld.pid" \
        --skip-networking --tmpdir=/tmp --character-set-server=utf8mb4 --collation-server=utf8mb4_unicode_ci \
        --innodb-snapshot-isolation=ON >>"$BOOTLOG" 2>&1 &
    pid=$!
    socket_query() {
        mariadb --no-defaults --protocol=socket --socket="$SOCKET" --user=mysql \
          --connect-timeout=2 --batch --skip-column-names
    }
    ready=0; i=0
    while [ "$i" -lt 60 ]; do
        if printf 'SELECT 1;\n' | socket_query >/dev/null 2>&1; then ready=1; break; fi
        kill -0 "$pid" 2>/dev/null || die BOOTSTRAP_SERVER_STOPPED
        i=$((i+1)); sleep 1
    done
    [ "$ready" = 1 ] || die BOOTSTRAP_TIMEOUT
    # Hash via SQL using hex bytes to avoid quoting user-provided passwords.
    # No secret is included in an external process command line or printed.
    mysql_hash() {
        hex=$(printf '%s' "$1" | od -An -v -tx1 | tr -d ' \n')
        printf "SET SESSION old_passwords=0; SELECT PASSWORD(CONVERT(UNHEX('%s') USING utf8mb4));\n" "$hex" |
          socket_query 2>>"$SQLLOG"
    }
    printf '%s\n' HJSTORE_DB_STAGE=PASSWORD_HASH
    ROOT_HASH=$(mysql_hash "$ROOT") || die ROOT_HASH_FAILED
    APP_HASH=$(mysql_hash "$PASSWORD") || die APP_HASH_FAILED
    printf '%s\n' "$ROOT_HASH" | grep -Eq '^\*[0-9A-F]{40}$' || die ROOT_HASH_INVALID
    printf '%s\n' "$APP_HASH" | grep -Eq '^\*[0-9A-F]{40}$' || die APP_HASH_INVALID
    printf '%s\n' HJSTORE_DB_STAGE=BOOTSTRAP_SQL
    # Escape SQL database grant wildcards: a literal underscore is not a pattern.
    GRANT_DB=$(printf '%s' "$DB" | sed 's/_/\\_/g')
    {
        printf "ALTER USER 'root'@'localhost' IDENTIFIED BY PASSWORD '%s';\n" "$ROOT_HASH"
        printf "CREATE DATABASE \`%s\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n" "$DB"
        printf "CREATE USER '%s'@'%%' IDENTIFIED BY PASSWORD '%s';\n" "$ACCOUNT" "$APP_HASH"
        printf "GRANT ALL PRIVILEGES ON \`%s\`.* TO '%s'@'%%';\n" "$GRANT_DB" "$ACCOUNT"
        printf "ALTER USER 'mysql'@'localhost' IDENTIFIED VIA unix_socket;\n"
        printf "REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'mysql'@'localhost';\n"
    } | socket_query >"$SQLLOG" 2>&1 || die BOOTSTRAP_SQL_FAILED
    printf '%s\n' HJSTORE_DB_STAGE=BOOTSTRAP_SHUTDOWN
    # Stop temporary server cleanly before declaring the volume ready.
    MYSQL_PWD="$ROOT" mariadb-admin --no-defaults --protocol=socket --socket="$SOCKET" --user=root shutdown >>"$BOOTLOG" 2>&1 || die BOOTSTRAP_SHUTDOWN_FAILED
    wait "$pid" || die BOOTSTRAP_EXIT_FAILED
    pid=
    printf '%s\n' HJSTOREVP-MARIADB-11.8-INIT-V1 >"$MARKER.tmp"
    mv "$MARKER.tmp" "$MARKER"
    unset ROOT PASSWORD ROOT_HASH APP_HASH
    printf '%s\n' HJSTORE_DB_INITIALIZATION_OK
fi
rm -f "$BOOTLOG" "$SQLLOG"
# Do not pass credentials to the long-running database process.
unset MYSQL_ROOT_PASSWORD MYSQL_PASSWORD MYSQL_ROOT_PASSWORD_FILE MYSQL_PASSWORD_FILE
trap - EXIT TERM INT
exec mariadbd --no-defaults --datadir="$DATA" --socket="$SOCKET" --pid-file="$RUN/mysqld.pid" \
    --bind-address=0.0.0.0 --port=3306 --skip-name-resolve --tmpdir=/tmp \
    --character-set-server=utf8mb4 --collation-server=utf8mb4_unicode_ci \
    --innodb-snapshot-isolation=ON
