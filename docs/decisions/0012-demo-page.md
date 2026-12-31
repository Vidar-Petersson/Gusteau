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

1. **The page is plain HTML and CSS, written by hand in `site/`.** The
   alternative was a command that exports the app's own templates. The page would then follow
   the app by itself, but a page that presents a project needs another text and another look
   than a plan to cook from. There is no build step, so what is in the folder is what is
   published. The price is that the figures must be changed by hand when the evals are run
   again.

2. **It shows one eval week.** Fetched offers are never published (see the README), and the
   eval weeks have made-up ones. `september-avoid-and-goals`, planned by Claude Haiku 5.5 on 23
   December 2026, was chosen because its first plan was sent back for having too little
   food, which shows the agent and the checks at work. What went wrong is on the page too: how
   the model reached the energy goal, and too much garlic.

3. **All of it is in English.** The app writes plans in Swedish, so the recipes and the
   shopping list are a translation, and the page says so.

4. **How it works comes before the food.** A first version opened with a large picture of the
   whole week, followed by recipes and the shopping list. Someone judging the project wants to
   know what it is, how the agent works and whether it does its job, so that comes first. The
   recipes and the shopping list are there to open for those who are curious.

5. **Three small scripts, and nothing loaded from other sites.** The scripts let the visitor try
   the page, and all of it is there without them. `row.js` lets the row of slices be dragged,
   thrown or stopped with a click; it moves with CSS alone. `run.js` plays the run where a plan
   was sent back. The times, answers and energy are those that were saved with the eval, ten
   times faster. `recipes.js` opens the recipe for a slice in the week. There is no library and
   no build step. Nothing moves by itself for visitors who have asked their device for less
   motion. The fonts are in the repository, and there are no cookies or statistics.

   A button that plans a real week was not an option: it needs a server, and an API key that
   anyone could spend from.

6. **The grain is weak, and it moves with the row.** The slices are SVG, with a smooth shade and
   shadow from two small images. The row that moves has grain on top at a tenth of its full
   strength. Grain that follows a moving slice looks like dirt on it, so it changes twelve
   times a second, as on film. It is one layer over the whole row with six frames side by side,
   which the browser can move without drawing anything again. The backgrounds have a fine grain
   that does not move. An SVG filter could make the grain in the browser instead, but
   ready-made images look the same everywhere. The four images are 100 kB together; a script
   drew them once and is not kept.

7. **A workflow of its own publishes it on every merge to `main` that changes `site/`.** Only
   that job may write to Pages. It does not wait for the tests on `main`, since they have
   passed on the pull request and a mistake here breaks nothing but the page.

## Consequences

- A test adds up the prices on the page and checks that the files it uses exist and that it
  loads nothing from elsewhere. It cannot tell whether the text is still true.
- The name comes from the film *Ratatouille*. The page alludes to the dish and uses nothing from
  the film.
