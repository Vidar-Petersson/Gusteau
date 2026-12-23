# Running Gusteau on a Raspberry Pi

This guide runs Gusteau in Docker on a Raspberry Pi: a web page you reach through an SSH
tunnel, the weekly run every Sunday morning, and an update every Saturday morning that
fetches the newest version by itself. It was written for Debian 13 on a 64-bit Pi with 1 GB
of memory, which is enough: the language model runs at Anthropic.

The choices behind it are in decision records [0007](decisions/0007-weekly-email.md) and
[0011](decisions/0011-docker.md). If the Pi already runs Gusteau with uv, do steps 1 and 2 and
then go to [Moving from uv to Docker](#moving-from-uv-to-docker).

In the commands, `pi` stands for however you reach your Pi with SSH, for example a
`Host` entry in `~/.ssh/config` on your own computer.

## 1. Check the clock

cron uses the Pi's own time zone, so check that it is yours:

```bash
timedatectl
sudo timedatectl set-timezone Europe/Stockholm   # if it is not
```

The containers use Swedish time. If you are somewhere else, add a line such as
`TZ=Europe/Helsinki` to `.env` in step 3.

## 2. Install Docker

These are the steps from [Docker's own guide for Debian](https://docs.docker.com/engine/install/debian/),
which adds Docker's package source so that `apt upgrade` keeps it up to date:

```bash
sudo apt update && sudo apt install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/debian
Suites: $(. /etc/os-release && echo "$VERSION_CODENAME")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Then let your own user run Docker, log out and in again, and check that it works:

```bash
sudo usermod -aG docker "$USER"
# log out and in again
docker run --rm hello-world
```

Members of the `docker` group can become root on the Pi, so add only yourself.

## 3. Settings

Docker needs three things from the repository (`compose.yaml` and the two files in
`deploy/`), and a clone is the easiest way to get them:

```bash
git clone https://github.com/Vidar-Petersson/Gusteau.git ~/Gusteau
mkdir -p ~/Gusteau/data
```

Copy `.env` from the computer where Gusteau already works. On that computer, in the
Gusteau folder:

```bash
scp .env pi:Gusteau/.env
```

Then, on the Pi, make it readable by you only:

```bash
chmod 600 ~/Gusteau/.env
id -u
```

If `id -u` does not say 1000, add `GUSTEAU_UID=` and `GUSTEAU_GID=` with the numbers from
`id -u` and `id -g` to `.env`, so that the containers may read it and write to `data/`.

The weekly run needs `ANTHROPIC_API_KEY`, your Coop store (`GUSTEAU_COOP_LEDGER`), and the
mail settings (`GUSTEAU_SMTP_USER`, `GUSTEAU_SMTP_PASSWORD`, `GUSTEAU_MAIL_TO`). `.env` and
the database in `~/Gusteau/data` stay on the Pi; they are never part of the image.

## 4. Start it

```bash
~/Gusteau/deploy/update.sh
```

This fetches the newest image, starts the web page and waits until it answers. Docker
starts it again whenever the Pi boots. To check the settings:

```bash
cd ~/Gusteau
docker compose exec web gusteau config
```

The page listens on the Pi only. To use it, open a tunnel from your own computer and leave
the window open while you use the page:

```bash
ssh -N -L 8000:localhost:8000 pi
```

Then open <http://localhost:8000/>. If your own computer already runs Gusteau on port
8000, use `-L 8001:localhost:8000` and <http://localhost:8001/> instead.

The page has no login: only people who can log in to the Pi with SSH can reach it.

**Now fill in your preferences and pantry on the page.** Check the batch-cooking days:
the first one is the day the plan starts and the day cron must run (step 6). If you
import ICA's offers, drag the bookmarklet again from this page's Offers page, because
the Pi has its own bookmarklet key.

## 5. Try the weekly run

```bash
cd ~/Gusteau
docker compose run --rm weekly --force
```

It fetches Coop's offers, plans the week and mails it. `--force` makes a new plan even if
the week already has one. If the mail does not arrive, the output says why.

## 6. Schedule it

```bash
crontab -e
```

Add the two lines from [deploy/crontab](../deploy/crontab): the weekly run at 07:00 on
Sundays, and the update at 07:00 on Saturdays. Change the last number of the first line if
your first batch-cooking day is another day (1 is Monday), and keep the update a day before.

To check that the lines work under cron's bare environment without waiting, run them the way
cron would. As the week already has a plan from step 5, the first one mails that plan again
and costs nothing:

```bash
env -i HOME="$HOME" PATH=/usr/bin:/bin /bin/sh -c 'cd "$HOME/Gusteau" && docker compose run --rm --no-TTY weekly >> data/weekly.log 2>&1'
env -i HOME="$HOME" PATH=/usr/bin:/bin /bin/sh -c '"$HOME/Gusteau/deploy/update.sh" >> "$HOME/Gusteau/data/update.log" 2>&1'
tail ~/Gusteau/data/weekly.log ~/Gusteau/data/update.log
```

cron does not catch up on a missed run: if the Pi is off at that time, run
`docker compose run --rm weekly` by hand. A run that fails tries once more after an hour,
and then mails you the error.

## Looking after it

```bash
cd ~/Gusteau
tail -n 50 data/weekly.log             # the weekly runs
tail -n 50 data/update.log             # the updates
docker compose logs --tail 50 web      # the web page
docker compose ps                      # is it running, and healthy?
```

### Updates

Every change merged to `main` that passes the tests becomes a new image, and the Saturday
update fetches the newest one. To update at once, run `~/Gusteau/deploy/update.sh`. If the
new version's web page does not answer, the script goes back to the version before and says
so in `data/update.log`.

The update replaces the image but not the files in `~/Gusteau`. When a change to
`compose.yaml` or `deploy/` matters to you, its pull request says so; run `git pull` in
`~/Gusteau` then. After a change to `.env`, run `docker compose restart web`.

To stay on a certain version, add it to `.env` and run the update script. The versions are
listed on the repository's [package page](https://github.com/Vidar-Petersson/Gusteau/pkgs/container/gusteau):

```bash
GUSTEAU_IMAGE=ghcr.io/vidar-petersson/gusteau:sha-1a2b3c4
```

### Backups

Each update first copies the database to `data/before-update.db`. To make a copy of your
own, and move it out of the folder:

```bash
cd ~/Gusteau
docker compose exec web gusteau backup data/copy.db
mv data/copy.db ~/gusteau-backup.db
```

It uses SQLite's backup API, so the copy is consistent even if the web page or a weekly
run is writing to the database at that moment; a plain `cp` could catch it half-written.
To restore, stop the web page (`docker compose stop web`), copy the backup over
`data/gusteau.db`, and start it again (`docker compose start web`).

## Moving from uv to Docker

For a Pi set up with the earlier version of this guide, with uv, cron and a systemd user
service. Settings, preferences, pantry and plans are kept: the containers use the same
`.env` and the same `data/`. Do it right after a weekly run, so that there is most of a week
to go back in if something is wrong.

First do step 2 above. Then copy the database, stop the old web page (it uses the same port)
and start the new one:

```bash
cd ~/Gusteau
git pull
uv run gusteau backup ~/gusteau-backup.db
systemctl --user disable --now gusteau-web
deploy/update.sh
```

Open the page through the tunnel and check that your preferences are there. Then run
`crontab -e`, **remove the old line** (the one with `uv run gusteau weekly`; with both lines
the plan would be mailed twice) and continue from step 6.

To go back to uv, stop the container, start the old service and put the old line back in
`crontab -e`:

```bash
cd ~/Gusteau
docker compose down
systemctl --user enable --now gusteau-web
```

```
0 7 * * 0 cd "$HOME/Gusteau" && "$HOME/.local/bin/uv" run gusteau weekly >> data/weekly.log 2>&1
```

When Docker has worked for a few weeks, the old setup can be removed:

```bash
rm ~/.config/systemd/user/gusteau-web.service
systemctl --user daemon-reload
rm -r ~/Gusteau/.venv
```
