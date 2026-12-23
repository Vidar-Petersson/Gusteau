# 0011: Docker images built by CI, fetched by the Raspberry Pi once a week

- **Status:** accepted
- **Date:** 2026-12-23
- **Milestone:** Docker and automatic deployment
- **Supersedes:** decisions 5 and 6 of [0007](0007-weekly-email.md), on how Gusteau runs on
  the Raspberry Pi. cron still starts the weekly run, and the web page is still reached
  through an SSH tunnel only.

## Context

Gusteau runs on a Raspberry Pi with 1 GB of memory, from a clone updated by hand with
`git pull`. Nothing checks that a new version starts there, and nothing goes back to the old
one if it does not. The repository is public and the Pi stands in a home network that
nothing outside can reach.

## Decisions

1. **Docker with Compose runs it.** An image holds Python, the dependencies and Gusteau as
   one tested unit, so the Pi runs exactly what CI ran. The cost is memory: the Docker
   daemon and containerd took about 130 MB idle on a test machine, and the Pi has about
   700 MB to spare.

   Podman was the alternative. It has no daemon and has updates with rollback built in,
   which suits a small computer better, but it is less widely used. The image works with
   both, so changing later means replacing `compose.yaml` and a script.

2. **The Pi fetches new versions; nothing pushes to it.** cron starts `deploy/update.sh` once
   a week. It fetches the newest image, starts it, waits for the health check (the front page,
   which also reads the database) and goes back to the version before if that fails.
   - *GitHub logging in over SSH* would deploy at once, but the Pi would have to be reachable
     from outside, and GitHub would hold a key to it.
   - *A self-hosted runner on the Pi* is what GitHub advises against for public repositories:
     a stranger's pull request could run code on it.
   - *Watchtower*, the usual tool for this, is no longer maintained, and does not check that
     the new version works.

   Once a week is enough because the weekly run is what matters. The update runs the day
   before, so a fix merged during the week is in time and there is a day to react.

3. **Every merge to `main` that passes CI is published.** Each pull request is reviewed and
   tested already, so a separate release step would add work and no safety. `latest` is the
   newest version, and every version also has a name of its own (`sha-1a2b3c4`), which `.env`
   can pin.

4. **CI tests the image before publishing it, and publishes that same image.** It is built on
   an ordinary runner and an ARM one, without emulation. On each, a script installs it with
   the real `compose.yaml` and update script, updates it, and replaces it with a broken
   version to see that it is rolled back. Only then does a separate job, the only one allowed
   to write to the registry and never run for a pull request, upload the two and join them
   under one name.

5. **Nothing private can reach the image.** `.dockerignore` leaves out everything except a
   short list of files. `.env` and `data/` are mounted from the Pi when a container starts.
   `.env` is mounted as a file rather than passed as environment variables, so that Gusteau
   reads it as it does elsewhere and `docker inspect` does not show the secrets.

6. **The container gets as little as possible:** an ordinary user, a read-only file system
   apart from `data/`, and no Linux capabilities. The page has to listen on all addresses
   *inside* the container, so what keeps it private is the published port, which is bound to
   the Pi's 127.0.0.1. The host-name check of [0006](0006-web-page.md) would be switched off by
   `--host 0.0.0.0`; the new option `--allowed-host` keeps it on.

7. **The update replaces the image, not the files next to it.** The script could `git pull` as
   well, but it runs with rights that equal root (the `docker` group), so what it does should
   change only when the owner of the Pi asks for it. The price is a `git pull` by hand when
   `compose.yaml` or the script changes.

## Consequences

- Going back to an older version does not undo a database migration. A migration must
  therefore leave the database usable by the version before: add tables and columns first,
  and remove old ones in a later release. The update also copies the database first.
- The health check covers the web page, not the weekly run, since a real run costs money and
  sends mail. A weekly run that fails still mails its error.
- A failed update is only noted in `data/update.log`. The old version keeps working, so
  this is not urgent, but nobody is told.
- Base images and dependencies get security fixes only when something is merged to `main`.
