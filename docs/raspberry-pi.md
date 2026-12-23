# Running Gusteau on a Raspberry Pi

This guide sets up the weekly run (`gusteau weekly`, started by cron every Sunday
morning) and the web page (a systemd service you reach through an SSH tunnel) on a
Raspberry Pi. It was written for Debian 13 on a 64-bit Pi with 1 GB of memory, which is
enough: Gusteau itself needs little, and the language model runs at Anthropic.

The choices behind it are in [decision record 0007](decisions/0007-weekly-email.md).

In the commands, `pi` stands for however you reach your Pi with SSH, for example a
`Host` entry in `~/.ssh/config` on your own computer.

## 1. Check the clock

cron uses the Pi's own time zone, so check that it is yours:

```bash
timedatectl
sudo timedatectl set-timezone Europe/Stockholm   # if it is not
```

## 2. Install git and uv

```bash
sudo apt update && sudo apt install -y git
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Log out and in again, so that `uv` is on your `PATH`. uv downloads Python 3.14 itself
the first time it is needed; the Pi's own Python is left alone.

## 3. Get the code

```bash
git clone https://github.com/Vidar-Petersson/Gusteau.git ~/Gusteau
cd ~/Gusteau
uv sync
uv run pytest -q
```

The tests need no network. If they pass, Python and
every dependency work on the Pi.

## 4. Settings

Copy `.env` from the computer where Gusteau already works. On that computer, in the
Gusteau folder:

```bash
scp .env pi:Gusteau/.env
```

Then, on the Pi, make it readable by you only and check it:

```bash
cd ~/Gusteau
chmod 600 .env
uv run gusteau config
```

The weekly run needs `ANTHROPIC_API_KEY`, your Coop
store (`GUSTEAU_COOP_LEDGER`), and the mail settings (`GUSTEAU_SMTP_USER`,
`GUSTEAU_SMTP_PASSWORD`, `GUSTEAU_MAIL_TO`). The Pi keeps its own database in
`~/Gusteau/data`, so it starts with no preferences, pantry or plans.

## 5. The web page

Install the service and start it. `enable-linger` lets it start when the Pi boots,
without anybody logged in.

```bash
mkdir -p ~/.config/systemd/user
cp ~/Gusteau/deploy/gusteau-web.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now gusteau-web
sudo loginctl enable-linger "$USER"
systemctl --user status gusteau-web
```

It listens on the Pi only. To use it, open a tunnel from your own computer and leave
the window open while you use the page:

```bash
ssh -N -L 8000:localhost:8000 pi
```

Then open <http://localhost:8000/>. If your own computer already runs Gusteau on port
8000, use `-L 8001:localhost:8000` and <http://localhost:8001/> instead.

The page has no login: only people who can log in to the Pi with SSH can reach it.

**Now fill in your preferences and pantry on the page.** Check the batch-cooking days:
the first one is the day the plan starts and the day cron must run (step 7). If you
import ICA's offers, drag the bookmarklet again from this page's Offers page, because
the Pi has its own bookmarklet key.

## 6. Try the weekly run

```bash
cd ~/Gusteau
uv run gusteau weekly --force
```

It fetches Coop's offers, plans the week and mails it. `--force` makes a new plan even if
the week already has one. If the mail does not arrive, the output says why.

## 7. Schedule it

```bash
crontab -e
```

Add the line from [deploy/crontab](../deploy/crontab). It runs at 07:00 on Sundays; change
the last number if your first batch-cooking day is another day (1 is Monday).

To check the line works under cron's bare environment without waiting for Sunday, run it
the way cron would. As the week already has a plan from step 6, this mails that plan
again and costs nothing:

```bash
env -i HOME="$HOME" /bin/sh -c 'cd "$HOME/Gusteau" && "$HOME/.local/bin/uv" run gusteau weekly >> data/weekly.log 2>&1'
tail data/weekly.log
```

cron does not catch up on a missed run: if the Pi is off at that time, run
`uv run gusteau weekly` by hand. A run that fails tries once more after an hour, and then
mails you the error.

## Looking after it

```bash
tail -n 50 ~/Gusteau/data/weekly.log        # the weekly runs
journalctl --user -u gusteau-web -n 50      # the web page
```

`data/weekly.log` appears after the first run from cron. If `journalctl --user` says
"No journal files were found", the Pi keeps no journal per user; read the web page's
lines from the system journal instead:

```bash
sudo journalctl --user-unit gusteau-web -n 50
```

To update Gusteau:

```bash
cd ~/Gusteau
git pull
systemctl --user restart gusteau-web
```

The next `uv run` installs any new dependencies by itself.

To back up your preferences, pantry and plans:

```bash
cd ~/Gusteau
uv run gusteau backup ~/gusteau-backup.db
```

It uses SQLite's backup API, so the copy is consistent even if the web page or a weekly
run is writing to the database at that moment; a plain `cp` could catch it half-written.
To restore, stop the web page (`systemctl --user stop gusteau-web`), copy the backup over
`data/gusteau.db`, and start it again.
