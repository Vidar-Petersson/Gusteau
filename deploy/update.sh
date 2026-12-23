#!/usr/bin/env bash
# Update Gusteau to the newest image, and go back to the old one if the new does not work.
#
# cron runs this once a week (deploy/crontab); run it by hand to update at once:
#
#   ~/Gusteau/deploy/update.sh
#
# Exit status: 0 if the newest version is running, 1 if it is not.
set -euo pipefail
cd "$(dirname "$0")/.."

previous=gusteau:previous # the version to go back to
backup=data/before-update.db

say() { echo "$(date '+%F %T') $*"; }
image_id() { docker image inspect --format '{{.Id}}' "$1" 2>/dev/null || true; }
commit() {
    docker image inspect --format \
        '{{slice (printf "%-7s" (index .Config.Labels "org.opencontainers.image.revision")) 0 7}}' "$1"
}
# Starts the web page and waits until its health check passes.
start() { docker compose up --detach --quiet-pull --wait --wait-timeout 180 web; }

image=$(docker compose config --images web)
old=$(image_id "$image")

if [[ -n $old ]]; then
    docker tag "$image" "$previous"
    if [[ -f data/gusteau.db ]]; then
        docker compose run --rm --no-TTY web backup "$backup"
    fi
fi

docker compose pull --quiet web
new=$(image_id "$image")

if start; then
    if [[ $new == "$old" ]]; then
        say "Already the newest version ($(commit "$image"))."
    else
        say "Updated to $(commit "$image")."
        # Old versions would fill the memory card in time. This removes only Gusteau's own.
        docker image prune --force --filter label=org.opencontainers.image.title=gusteau >/dev/null
    fi
    exit 0
fi

say "Version $(commit "$image") does not start. The end of its log:"
docker compose logs --no-log-prefix --tail 30 web || true
if [[ -z $old || $new == "$old" ]]; then
    say "There is no earlier version to go back to."
    exit 1
fi
docker tag "$previous" "$image"
if start; then
    say "Went back to $(commit "$image"). The database as it was before is in $backup."
else
    say "The earlier version does not start either."
fi
exit 1
