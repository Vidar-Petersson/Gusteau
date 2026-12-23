# 0007: The weekly run: Coop only, by email, from the Raspberry Pi

- **Status:** accepted; decisions 5 and 6 superseded by [0011](0011-docker.md)
- **Date:** 2026-12-23
- **Milestone:** M6

## Context

Gusteau's goal is that nobody has to think about what to cook or buy after a long day.
So far a person runs every step: fetch the offers, plan, read the plan. M6 makes the
week arrive by itself. ICA's offers can only come in through the user's browser (decision
record 0002), which a scheduled run cannot do.

## Decisions

1. **The weekly run uses Coop only, fully automatically.** It fetches Coop's offers, plans
   the week and mails it, with no reminder and no click. ICA's offers are used when they
   have been imported and are still valid, but nothing waits for them. A reminder mail
   ("send ICA's offers before Sunday") was the alternative; a step a person must remember
   every week is the thing Gusteau is meant to remove. Getting ICA's offers without a
   click is left as future work.

2. **The mail is the whole plan in HTML, with the Markdown as its plain-text part.** It
   is laid out from the same `plan_view` as the web page and `gusteau plan show`, so the
   three never disagree. It works in the shop without the home network, which a link to
   the web page would not. The HTML uses inline styles and tables, because mail programs
   drop most of what browsers understand.

3. **Sending is SMTP to Gmail with an app password, behind a `Sender` interface.** A
   separate Gmail account for Gusteau keeps the user's own account out of it. SMTP needs
   only the standard library; Gmail's API would need OAuth and a Google Cloud project. A
   `FakeSender` keeps messages for tests, and another way of sending would be one class.

4. **A failed run tries once more after an hour, then mails the error.** A run nobody
   watches must never fail silently, but most failures (the API busy, a network blip)
   pass. The wait is a sleep inside the run, so the scheduler needs no second entry.
   Failures that waiting will not fix (a bug, or no usable offers at all) are mailed at once.
   A plan that was made but not mailed is kept, so the retry mails it rather than paying
   for another one; for the same reason a run mails the week's plan if one already exists,
   and `--force` plans again.

5. **It runs on the Raspberry Pi, straight from a clone with uv, started by cron.** The Pi
   is always on, and has 1 GB of memory: Docker would add a daemon and images for what
   is one command and one small web server, so it is left for later. cron was chosen over
   a systemd timer as the simpler and better-known tool; the price is that a run missed
   while the Pi is off is not caught up. The repository is public, so the Pi clones it
   over HTTPS and updates with `git pull`.

6. **The web page runs on the Pi as a systemd user service, reached through an SSH
   tunnel.** It listens on the Pi's loopback address only, so it still needs no login:
   only someone who can log in to the Pi can reach it. The Pi keeps its own database
   and starts empty; preferences and pantry are filled in there.

## Consequences

- The week's plan uses fewer offers (one store, a few dozen food offers), so it may save
  less than a plan with both stores.
- Gmail's app passwords need two-step verification on the sending account.
- The plan starts on the first cooking day, when the user shops. Coop's offer weeks run
  Monday to Sunday, so a Sunday plan uses offers on their last valid day.
