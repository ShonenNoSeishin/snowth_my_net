#!/bin/sh
# snowth_my_net — update the server edition:
#
#   ./update.sh                 the latest release: fetched, checked, installed
#   ./update.sh --check         only say which version there is
#   ./update.sh --from FOLDER   from the files of a release copied there (no Internet needed)
#   ./update.sh --rollback      back to the version before the last update
#
# The release is refused unless it is signed with the key the installed version knows. The
# configuration, the secrets, the data and the exports are not touched. If the new version does
# not start, the previous one comes back by itself, with the data as it was.
set -eu
cd "$(dirname "$0")"

say() { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
die() { printf 'update: %s\n' "$*" >&2; exit 1; }

IMAGE="snowth_my_net:${SNOWTH_VERSION:-latest}"
NGINX="snowth_my_net-nginx:${SNOWTH_VERSION:-latest}"

# The checks and the exchange of files run in a throwaway container without any capability;
# with $NETWORK=none except to fetch. $1: the image; the rest: arguments of 'update'.
tool() {
    image=$1; shift
    docker run --rm --network "${NETWORK:-none}" --user "$(id -u):$(id -g)" \
        --cap-drop ALL --security-opt no-new-privileges:true --read-only \
        --tmpfs /tmp:rw,noexec,nosuid,nodev,size=256m \
        -v "$PWD:/deploy" ${FROM:+-v "$FROM:/from:ro"} \
        "$image" update --dir /deploy --edition server "$@"
}

answers() {
    tries=0
    until docker compose exec -T nginx wget -q -O /dev/null --no-check-certificate \
            https://127.0.0.1/healthz 2>/dev/null; do
        tries=$((tries + 1))
        [ "$tries" -lt 45 ] || return 1
        sleep 2
    done
}

# The installed version reads the data: a database made by a newer one is refused.
reads_data() { docker compose run --rm --no-deps -T snowth show runs >/dev/null 2>&1; }

# The database copied from one folder to the other, by the user the service runs as and in a
# container that sees those two folders only: data/ is written by the service, and a link left
# there must not lead a copy made by root to another file of this server.
copy_data() {
    docker run --rm --network none --user "$OWNER" --cap-drop ALL --read-only \
        --security-opt no-new-privileges:true -v "$PWD/$1:/from:ro" -v "$PWD/$2:/to" \
        --entrypoint /bin/sh "$IMAGE" -c '
            rm -f /to/state.sqlite /to/state.sqlite-wal /to/state.sqlite-shm
            for f in state.sqlite state.sqlite-wal state.sqlite-shm; do
                [ ! -f "/from/$f" ] || [ -L "/from/$f" ] || cp -p "/from/$f" "/to/$f" || exit 1
            done'
}

data_back() { [ ! -d .update/data ] || copy_data .update/data data; }

images_back() {
    docker tag "${IMAGE%:*}:previous" "$IMAGE"
    docker tag "${NGINX%:*}:previous" "$NGINX"
}

go_back() {
    say "$1: the previous version comes back"
    docker compose stop web snowth nginx >/dev/null 2>&1 || true
    tool "${IMAGE%:*}:previous" --rollback
    images_back
    data_back
    docker compose up -d --force-recreate
    answers || die "the previous version does not answer either: docker compose logs"
    die "the update was not installed; the previous version runs, with its data"
}

main() {
    FROM=
    case "${1:-}" in
        "" | --check | --rollback) ;;
        --from) FROM=$(cd "${2:?a folder is needed}" && pwd) ;;
        *) die "usage: ./update.sh [--check | --from FOLDER | --rollback]" ;;
    esac
    [ -f .env ] || die "nothing is installed here: run ./install.sh first"
    OWNER=$(sed -n 's/^SNOWTH_UID=\([0-9]*\)$/\1/p' .env):$(sed -n 's/^SNOWTH_GID=\([0-9]*\)$/\1/p' .env)
    case "$OWNER" in :* | *:) OWNER=10001:10001 ;; esac
    docker image inspect "$IMAGE" >/dev/null 2>&1 || die "no image $IMAGE: run ./install.sh first"

    if [ "${1:-}" = --check ]; then
        NETWORK=bridge tool "$IMAGE" --check
        exit
    fi
    if [ "${1:-}" = --rollback ]; then
        docker image inspect "${IMAGE%:*}:previous" >/dev/null 2>&1 || die "no previous version"
        step "Back to the previous version"
        docker tag "$IMAGE" "${IMAGE%:*}:undone"
        docker compose stop web snowth nginx
        tool "$IMAGE" --rollback
        images_back
        if ! reads_data; then
            say "the data was changed by the newer version: the copy made before it comes back"
            data_back
        fi
        docker compose up -d --force-recreate
        answers || die "the interface does not answer: docker compose logs web nginx"
        say "done"
        exit
    fi

    step "1/4 Fetching and checking the release"
    if [ -n "$FROM" ]; then tool "$IMAGE" --prepare --from /from
    else NETWORK=bridge tool "$IMAGE" --prepare; fi

    step "2/4 Building the new version (the current one still runs)"
    docker tag "$IMAGE" "${IMAGE%:*}:previous"
    docker tag "$NGINX" "${NGINX%:*}:previous"
    tool "$IMAGE" --swap
    docker compose build --pull || {
        tool "${IMAGE%:*}:previous" --rollback
        images_back
        die "the build failed: nothing was changed, the current version still runs"
    }

    step "3/4 Copying the data, then starting"
    docker compose stop web snowth
    rm -rf .update/data
    mkdir -m 700 .update/data
    [ "$(id -u)" -ne 0 ] || chown "$OWNER" .update/data
    copy_data data .update/data || go_back "the data cannot be copied"
    docker compose up -d --force-recreate || go_back "it does not start"

    step "4/4 Checking that it answers"
    answers || go_back "it does not answer"
    reads_data || go_back "it does not read the data"
    say "updated. To go back: ./update.sh --rollback"
}

# Read whole before it runs: this very file is replaced on the way.
main "$@"; exit
