#!/bin/sh
# snowth_my_net — server installation, in one command:
#
#   ./install.sh
#
# 1. checks Docker, 2. builds the images, 3. opens the setup form (a page on this machine,
# reached through a one-time link), 4. starts the service and waits until it answers.
# Run it again to change the settings: the previous configuration is kept in backup-<time>/.
#
# The form runs in a throwaway container with no capability, a read-only file system and its
# port published on 127.0.0.1 only: what is typed there (SNMP secrets, the admin password)
# never crosses the network and never reaches a log.
set -eu

cd "$(dirname "$0")"

say() { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
die() { printf 'install: %s\n' "$*" >&2; exit 1; }

# ------------------------------------------------------------------ 1. what is needed

step "1/4 Checking Docker"
command -v docker >/dev/null 2>&1 ||
    die "Docker is not installed. See https://docs.docker.com/engine/install/ then run me again."
docker compose version >/dev/null 2>&1 ||
    die "the Docker Compose plugin is missing (package docker-compose-plugin)."
docker info >/dev/null 2>&1 ||
    die "this user cannot use Docker: add it to the 'docker' group (then log in again), or run with sudo."
[ -f compose.yml ] && [ -f Dockerfile ] ||
    die "run me from the snowth_my_net folder (compose.yml not found)."

# The containers run as this user, so that the files they write stay yours. As root, they run
# as an unprivileged user (10001) instead, and the folders are handed to it.
if [ "$(id -u)" -eq 0 ]; then
    RUN_UID=10001
    RUN_GID=10001
else
    RUN_UID=$(id -u)
    RUN_GID=$(id -g)
fi

PORT=${SNOWTH_SETUP_PORT:-8765}
# The tag Compose gives the image: the environment first, then .env.
TAG=${SNOWTH_VERSION:-$(sed -n "s/^SNOWTH_VERSION=[\"']\{0,1\}\([A-Za-z0-9_.-]*\).*/\1/p" .env 2>/dev/null |
    tail -n 1)}
IMAGE="snowth_my_net:${TAG:-latest}"
LANGUAGE=fr
case "${LANG:-}" in en*|C|POSIX) LANGUAGE=en ;; esac

# Names proposed for the certificate: this host's name and addresses.
NAMES=$( (hostname -f 2>/dev/null || hostname 2>/dev/null || true) | tr -d ' ')
ADDRESSES=$( (hostname -I 2>/dev/null || true) | tr ' ' '\n' | grep -v ':' | tr '\n' ',' )
HOSTNAMES="${NAMES:+$NAMES,}${ADDRESSES}"

ZONE=$(timedatectl show -p Timezone --value 2>/dev/null || true)
[ -n "$ZONE" ] || ZONE=$(cat /etc/timezone 2>/dev/null || true)
[ -n "$ZONE" ] || ZONE=$(readlink /etc/localtime 2>/dev/null | sed -n 's|.*zoneinfo/||p')
[ -n "$ZONE" ] || ZONE=UTC
say "ok: $(docker --version)"

# ------------------------------------------------------------------ 2. the images

step "2/4 Building the images (a few minutes the first time)"
docker compose build --pull

mkdir -p config/extensions data output secrets
chmod 700 secrets

# ------------------------------------------------------------------ 3. the form

step "3/4 The setup form"
if [ -n "${SSH_CONNECTION:-}" ]; then
    SERVER=$(printf '%s' "$SSH_CONNECTION" | awk '{print $3}')
    say "You are connected over SSH: the form is only reachable from this server. On your own"
    say "computer, open a tunnel first, in another terminal:"
    say ""
    say "    ssh -N -L $PORT:127.0.0.1:$PORT $(id -un)@$SERVER"
    say ""
    say "then open the link below in your browser."
fi
say "Fill in the form; this terminal waits (half an hour at most). Ctrl+C cancels: nothing is"
say "written before the form is sent."
say ""

docker run --rm --name snowth_my_net_setup \
    --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev,size=16m \
    --cap-drop ALL --security-opt no-new-privileges:true --pids-limit 64 \
    --user "$(id -u):$(id -g)" \
    --publish "127.0.0.1:$PORT:8765" \
    --volume "$PWD:/setup" \
    --env TZ="$ZONE" \
    --entrypoint snowth_my_net \
    "$IMAGE" setup --dir /setup --listen 0.0.0.0 --port 8765 --public-port "$PORT" \
        --hostnames "$HOSTNAMES" --timezone "$ZONE" --uid "$RUN_UID" --gid "$RUN_GID" \
        --language "$LANGUAGE" ||
    die "the form was not sent: nothing was changed."

if [ "$(id -u)" -eq 0 ]; then
    chown -R "$RUN_UID:$RUN_GID" config data output secrets
    chown "$RUN_UID:$RUN_GID" .env
fi

# ------------------------------------------------------------------ 4. start and check

step "4/4 Starting snowth_my_net"
# Recreated, not restarted: the configuration is mounted as a single file, and a container
# started before keeps reading the file it was given.
docker compose up -d --force-recreate

HTTPS_PORT=$(sed -n 's/^SNOWTH_HTTPS_PORT=//p' .env)
HOST=$(sed -n 's/^SNOWTH_TLS_HOSTS=//p' .env | cut -d, -f1)
ADMIN=$(sed -n '/^web:/,$ s/^ *- name: //p' config/snowth_my_net.yml | head -n 1)
tries=0
until docker compose exec -T nginx wget -q -O /dev/null --no-check-certificate \
        https://127.0.0.1/healthz 2>/dev/null; do
    tries=$((tries + 1))
    [ "$tries" -lt 60 ] ||
        die "the interface does not answer after two minutes: docker compose logs web nginx"
    sleep 2
done

say ""
say "snowth_my_net is running."
say ""
say "    https://${HOST:-localhost}:${HTTPS_PORT:-8443}"
say ""
say "Sign in as '${ADMIN:-admin}' with the password chosen in the form. The browser warns once"
say "about the certificate: it is made by this server for itself."
say "The first collect starts now; the devices appear within a few minutes."
