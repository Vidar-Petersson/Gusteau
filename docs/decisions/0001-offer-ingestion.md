# 0001: How weekly offers are fetched, parsed and stored

- **Status:** accepted
- **Date:** 2026-12-07
- **Milestone:** M1

## Context

Gusteau plans meals around the week's offers at my local ICA and Coop stores. Neither
chain has a public API. Both have unofficial endpoints that their own websites use:

- **ICA** renders the store's offers page on the server and embeds the data as a
  JavaScript object, `window.__INITIAL_DATA__`, with the offers under `weeklyOffers`.
  Prices are display text such as "2 för 40 kr".
- **Coop** has a JSON API, `dke/offers/sorting-groups/{ledger}`, which needs a
  subscription key that coop.se publishes in plain text in its own pages. Prices are
  structured numbers.

These endpoints can change without notice, so the design has to make breakage easy to
spot and quick to fix.

## Decisions

1. **One adapter per chain, one common model.** Each adapter turns its chain's data into
   the same `Offer` model. Nothing after the adapter knows which chain an offer came from.

2. **Validate raw data with Pydantic models, not dictionary lookups.** The fields we use
   are declared as small private models (`_RawOffer`, ...). Each offer is validated on
   its own, so one malformed offer is skipped instead of failing the whole week, and
   pyright can check the code that uses the data.

3. **Parse price text into numbers in code.** `parse_deal_text` turns "3 för 25 kr" into
   a structured `Deal` with regular expressions, covered by tests. Text it cannot
   interpret becomes `DealKind.UNKNOWN` with the text kept, so the LLM can still read it.
   This follows the project rule that the LLM never does arithmetic.

4. **Store offers as JSON in SQLite, with a few real columns.** Each fetch is a row in
   `offer_fetch`; each offer is a row in `offer` with its id, end date and the whole
   `Offer` as JSON. The model will change often early on, and this avoids a migration
   per field. The cost is that querying on fields inside the JSON is clumsier.

5. **Keep the raw download.** It is written to `data/raw/` before parsing. When a store
   changes its format, the failing input is already on disk, and
   `gusteau offers parse` re-runs the parser on it offline.

6. **Read Coop's key from coop.se on every run.** It is published, but it can rotate, so
   it is never stored or committed.

## Alternatives considered

- **Headless browser (Playwright) for both chains.** More robust against some changes,
  but slow, heavy on a Raspberry Pi and unnecessary while plain HTTP works. Kept as a
  fallback if a chain starts blocking plain requests.
- **Third-party aggregators** (Matpriskollen, Tjek). No open API for individuals.
- **A column per offer field.** Cleaner SQL, but every model change needs a migration.
  Worth revisiting once the model settles.
- **Letting the LLM read the raw pages directly.** Simple, but expensive, slow,
  untestable and it would put arithmetic in the model's hands.

## Consequences

- The parsers were written against documented field names and synthetic fixtures, not
  a live response, because the development environment cannot reach ica.se or coop.se.
  The first live fetch may need small fixes; the saved raw file makes that quick.
- The first live run (2026-12-11) confirmed this. Coop's answer lists every offer once
  under `offers`, and `sortingGroups[].teamCategories` names the `categoryTeam` values
  each group holds, so the adapter was changed to read that. ICA's data has no start
  date, and both chains have "Köp 3 betala för 2" deals and ICA "+pant" prices, which
  are now parsed. A fetch that parses to no offers is now an error, so a format change
  can no longer save an empty week silently.
- In the same run, www.ica.se answered plain HTTP requests with 403 (bot protection),
  both for the offers page and for the store sitemap. ICA's parser works on a page
  saved from a browser. How Gusteau gets ICA's offers is decided in
  [0002](0002-ica-offers-from-the-browser.md).
- Regular (non-offer) prices are not available yet. Coop's product search could add
  them later.
