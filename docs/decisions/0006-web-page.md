# 0006: The web page: server-rendered, no login, guarded against other sites

- **Status:** accepted
- **Date:** 2026-12-18
- **Milestone:** M5

## Context

Until now everything has been done on the command line: preferences in YAML, the pantry
one command at a time, ICA's offers by saving a page and importing the file. A small web
page makes the weekly routine easier and is where the ICA bookmarklet (decision record
0002) will send its offers. It runs on the user's own computer, later on a Raspberry Pi
at home, for one person. Planning stays on the command line for now; the weekly
scheduled run comes in M6.

## Decisions

1. **What the page does:** preferences, the pantry, importing ICA's offers, and showing
   saved plans with a shopping list that can be ticked off in the shop. It does not start
   a plan. Planning takes up to a minute and would need a background job with progress
   reporting, which belongs with the scheduled run in M6.

2. **Pages are rendered on the server with Jinja2; htmx updates small parts.** Every
   page is plain HTML with ordinary forms, so it works without JavaScript. Where a full
   reload would be clumsy (adding to the pantry, ticking off the list), htmx sends the
   same request and swaps in the returned part of the page. A single-page app (React and
   a JSON API) would mean a second language, a build step and the same validation twice,
   for a few forms and lists. FastAPI was chosen in the architecture for its typed
   requests; Pico.css styles plain HTML without classes. Both third-party files are kept
   in the repository rather than loaded from a CDN, so the page loads nothing from other
   sites.

3. **The preferences form is written by hand, and `Preferences` checks it.** The form is
   first read into `PreferencesForm`, which accepts anything a browser can send, and then
   validated by the same `Preferences` model as the YAML on the command line. The rules
   live in one place, a rejected form is shown again exactly as typed with the problem
   next to its field, and the help under each field is the model's own description.
   Generating the form from the model's JSON schema was the alternative: neat for many
   models, but for one model of fifteen fields the generator would be more code than the
   form, and labels and grouping would be harder to control.

4. **No login; it listens on 127.0.0.1 by default.** One person on their own computer
   needs no accounts. `gusteau web --host` can open it to the network with a warning. A
   password (or a login in front of it) comes when it moves to a shared network.

5. **Two guards keep other websites out even without a login.**
   - *Host header:* requests are only answered for `127.0.0.1` and `localhost` (and the
     host given to `--host`). This stops DNS rebinding, where a hostile site points its
     own domain at 127.0.0.1 and then reads Gusteau's answers as if they were its own.
   - *Cross-site changes:* a form on another site can be submitted to
     `http://127.0.0.1:8000` (cross-site request forgery). Browsers say where a request
     comes from in `Sec-Fetch-Site` (and `Origin` in older ones), so a POST from another
     site is refused, except on paths meant for it, such as the ICA import.

   Reading pages is still allowed from anywhere, so a link from elsewhere works.

6. **The ICA bookmarklet submits an ordinary form in a new tab.** It finds the
   `weeklyOffers` list in the page's `window.__INITIAL_DATA__` and posts it, with the
   page address, to `/offers/ica`. This settles the open detail in decision record 0002:
   a background `fetch()` from an HTTPS page to a local HTTP server can be stopped by
   mixed-content rules, CORS, the page's content security policy and the browser's
   local-network protection, while a page is allowed to navigate to another site.

   This is the one path that takes posts from another site, and the origin cannot
   vouch for them: when an HTTPS page posts to plain HTTP, browsers send `Origin: null`
   (the Fetch standard hides the origin on a downgrade). The first live test was refused
   for exactly this reason. So the bookmarklet carries a secret token, made once and kept
   in the data directory, and a post without it is refused whatever its origin. The
   store comes from the page address and must match `GUSTEAU_ICA_STORE_ID` if that is
   set. Uploading a saved page
   stays as the fallback, and both end in the same parser as `gusteau offers import`.
   A week is sent as one form field of a few hundred kilobytes, so the import reads forms
   of up to 20 MB instead of Starlette's default 1 MB per field.

7. **The interface is in English; the plan stays in Swedish.** The code, the
   documentation and the repository are in English, so the page matches them. The weekly
   plan is read in the kitchen and in the shop next to Swedish product names, so it stays
   Swedish.

8. **A plan is laid out once, as text, and shown as Markdown or HTML.** `plan_view`
   works out every line of a plan (the week, cooking days, shopping list, recipes), and
   `render_plan` and the web page only arrange it. The command line and the page cannot
   drift apart, and the shopping list's lines get stable keys (`offer:c3`, `other:lök`)
   that the page uses to remember what has been bought (`plan_bought`, migration 5).
   Each line is a small form with a button, so ticking works without JavaScript too.

## Consequences

- The web page and the command line share the models and the database, so neither can
  accept preferences the other would reject.
- Each request opens its own SQLite connection inside the endpoint. SQLite connections
  must stay in one thread, and FastAPI may run a dependency's setup and clean-up in
  different threads.
- Tests use FastAPI's test client against a temporary database: no server, no network.
- Moving to a Raspberry Pi or a cloud server needs a login and HTTPS first.
