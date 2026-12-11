# 0002: ICA's offers come from the user's browser, not a script

- **Status:** accepted
- **Date:** 2026-12-11
- **Milestone:** M1 (import), M5 (bookmarklet)
- **Amends:** [0001](0001-offer-ingestion.md), which assumed both chains could be fetched
  over plain HTTP

## Context

The first live run showed that www.ica.se answers Gusteau's requests with HTTP 403,
both for the store's offers page and for the store sitemap. The response comes from
the site's bot protection, which tells scripts apart from browsers. The same page opens
normally in a browser, and the existing parser reads every offer from a saved copy.

So the parsing works; the problem is only how the page reaches Gusteau.

## Options considered

1. **Headless browser** (Playwright) that looks like a normal browser. Fully automatic,
   but it deliberately works around a protection ICA has chosen to put there, it is
   heavy on a Raspberry Pi, and it can break whenever the protection changes.
2. **Bookmarklet in the user's own browser.** While looking at the offers page, one
   click reads `window.__INITIAL_DATA__` and sends the offers to Gusteau's web server.
   A person is browsing as usual; Gusteau only reads what the browser already shows.
3. **Import a saved page.** Save the page and run `gusteau offers import ica <file>`.
   Same idea as 2 with no web server, but a few more steps each week.
4. **Coop only** for now.

## Decision

Option 2, with option 3 as the way in until the web page exists:

- Now (M1): `gusteau offers import ica <file>` parses a saved page, keeps a raw copy
  and stores the offers, exactly like a fetch. `offers fetch` downloads Coop and, for
  ICA, prints the page address and how to import it. The ICA download code and the
  sitemap-based store search are removed; the store id is read from the page address.
- Later (M5): a bookmarklet posts the page's offers to the web server, which reuses
  the same parser.

## Consequences

- Getting ICA's offers takes one manual step a week. The weekly email can remind the
  user and link to the page.
- Gusteau respects the site's choice to block scripts, and needs no browser engine on
  the server.
- Open detail for M5: ica.se is served over HTTPS and a home server usually is not, so
  browsers may block a bookmarklet from posting to it directly (mixed content). Fallbacks
  are a top-level form submission to Gusteau's page or copying the offers to the
  clipboard and pasting them there.
- If ICA later offers an open way to read offers, it can replace the import without
  touching the parser or the planner.
