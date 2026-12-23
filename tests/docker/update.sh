#!/usr/bin/env bash
# Test an image the way the Raspberry Pi uses it: install it with compose.yaml, update it
# with deploy/update.sh, and check that a broken version is rolled back.
#
#   docker build -t gusteau:test . && tests/docker/update.sh gusteau:test
#
# It runs in a temporary folder with its own Compose project, port and registry, so a real
# installation on the same computer is left alone. CI runs it for every pull request.
set -euo pipefail

tested=${1:?usage: update.sh IMAGE}
repo=$(cd "$(dirname "$0")/../.." && pwd)
folder=$(mktemp -d)
registry=gusteau-test-registry

export COMPOSE_PROJECT_NAME=gusteau-test
export GUSTEAU_IMAGE=localhost:5055/gusteau:latest GUSTEAU_PORT=8055
GUSTEAU_UID=$(id -u) GUSTEAU_GID=$(id -g)
export GUSTEAU_UID GUSTEAU_GID

cleanup() {
    docker compose --project-directory "$folder" down --timeout 5 >/dev/null 2>&1 || true
    docker rm --force "$registry" >/dev/null 2>&1 || true
    rm -rf "$folder"
}
trap cleanup EXIT

check() { # check DESCRIPTION COMMAND...
    if "${@:2}"; then echo "ok: $1"; else echo "FAILED: $1" >&2 && exit 1; fi
}
status() { curl --silent --output /dev/null --write-out '%{http_code}' "$@" http://localhost:8055/; }
release() { # release IMAGE: publish it as the newest version, as CI does
    docker tag "$1" "$GUSTEAU_IMAGE"
    docker push --quiet "$GUSTEAU_IMAGE" >/dev/null
    docker rmi "$GUSTEAU_IMAGE" >/dev/null
    if [[ -n ${running:-} ]]; then docker tag "$running" "$GUSTEAU_IMAGE"; fi
}
updated_with() { # updated_with STATUS TEXT: update, and expect this exit status and log line
    local code=0 log
    log=$(deploy/update.sh 2>&1) || code=$?
    [[ $code == "$1" && $log == *"$2"* ]] || { echo "exit status $code: $log" >&2 && return 1; }
}

docker rm --force "$registry" >/dev/null 2>&1 || true
docker run --detach --name "$registry" --publish 127.0.0.1:5055:5000 registry:3 >/dev/null
curl --silent --output /dev/null --retry 20 --retry-delay 1 --retry-all-errors http://localhost:5055/v2/

cp --recursive "$repo/compose.yaml" "$repo/deploy" "$folder/"
cd "$folder"
mkdir data
echo "GUSTEAU_MAIL_TO=you@example.com" >.env
chmod 600 .env

release "$tested"
check "a first update installs Gusteau" updated_with 0 "Updated to"
running=$(docker inspect --format '{{.Image}}' "$(docker compose ps --quiet web)")
check "the web page answers" test "$(status)" = 200
check "other host names are refused" test "$(status --header 'Host: evil.example')" = 400
check ".env is read" grep --quiet "mail_to = you@example.com" \
    <(docker compose exec --no-TTY web gusteau config)
check "the database is written, by this user" test "$(stat --format %u data/gusteau.db)" = "$(id -u)"
check "the weekly run can start" grep --quiet "Usage: gusteau weekly" \
    <(docker compose run --rm --no-TTY weekly --help 2>&1)

check "nothing new, nothing changed" updated_with 0 "Already the newest version"
check "the database is backed up first" test -s data/before-update.db

docker build --quiet --tag gusteau:test-newer - >/dev/null <<<"FROM $tested
LABEL org.opencontainers.image.revision=newer00"
release gusteau:test-newer
check "a new version is installed" updated_with 0 "Updated to newer00."
running=$(docker inspect --format '{{.Image}}' "$(docker compose ps --quiet web)")

docker build --quiet --tag gusteau:test-broken - >/dev/null <<<"FROM $tested
LABEL org.opencontainers.image.revision=broken0
ENTRYPOINT [\"false\"]"
release gusteau:test-broken
check "a broken version is rolled back" updated_with 1 "Went back to newer00."
check "the web page still answers" test "$(status)" = 200

docker rmi --force gusteau:test-newer gusteau:test-broken >/dev/null
echo "All checks passed."
