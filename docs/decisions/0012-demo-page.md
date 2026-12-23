# 0012: A handwritten demo page on GitHub Pages

- **Status:** accepted
- **Date:** 2026-12-24
- **Milestone:** Public demo page

## Context

Gusteau runs at home with no login, so nobody else can see it work. A public page should
show the result and how it is made to someone who will spend two minutes on it, such as a
recruiter, without installing anything. GitHub Pages is free and serves files only: it
cannot run Python or keep an API key, so the page shows a saved week and cannot plan one.

## Decisions

1. **The page is plain HTML, CSS and a little JavaScript, written by hand in `site/`.** The
   alternative was a command that exports the app's own templates. The page would then follow
   the app by itself, but a page that presents a project needs another text and another look
   than a plan to cook from. There is no build step, so what is in the folder is what is
   published. The price is that the figures must be changed by hand when the evals are run
   again.

2. **It shows one eval week.** Fetched offers are never published (see the README), and the
   eval weeks have made-up ones. `september-avoid-and-goals`, planned by Claude Haiku 5.5 on 23
   December 2026, was chosen because its first plan was sent back for having too little
   food, which shows the agent and the checks at work. Its weak spots are described on the
   page too: few dishes, too little protein and too much garlic.

3. **All of it is in English.** The app writes plans in Swedish, so the recipes and the
   shopping list are a translation, and the page says so.

4. **The page loads nothing from other sites.** The fonts are in the repository, and there are
   no cookies or statistics. What a visitor ticks off the shopping list stays in their browser.

5. **It works without JavaScript.** The script lets a visitor pick a meal in the pan and
   remembers the ticks. The same week is also there as a table.

6. **A workflow of its own publishes it on every merge to `main` that changes `site/`.** Only
   that job may write to Pages. It does not wait for the tests on `main`, since they have
   passed on the pull request and a mistake here breaks nothing but the page.

## Consequences

- A test adds up the prices on the page and checks that the files it uses exist and that it
  loads nothing from elsewhere. It cannot tell whether the text is still true.
- The name comes from the film *Ratatouille*. The page alludes to the dish and uses nothing from
  the film.
