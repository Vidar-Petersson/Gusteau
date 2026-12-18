"""The ICA bookmarklet: one click on ICA's offers page sends the week's offers to Gusteau.

ica.se blocks scripts (decision record 0002), so the offers come from the user's own
browser. The page keeps its data in ``window.__INITIAL_DATA__``; the bookmarklet finds the
``weeklyOffers`` list in it and submits it, with the page address, as an ordinary form to
Gusteau in a new tab.

A form, rather than ``fetch()`` in the background, because browsers let a page navigate
to another site far more freely than they let it read from one: a background request from
an HTTPS page to a local HTTP server can be blocked by mixed-content rules, CORS, the
page's own content security policy or the browser's local-network protection.
"""

import re

IMPORT_PATH = "/offers/ica"

_SOURCE = """
(() => {
  const find = (value, depth) => {
    if (!value || typeof value !== "object" || depth > 8) return null;
    if (Array.isArray(value.weeklyOffers)) return value.weeklyOffers;
    for (const key in value) {
      const found = find(value[key], depth + 1);
      if (found) return found;
    }
    return null;
  };
  const offers = find(window.__INITIAL_DATA__, 0);
  if (!offers) {
    alert("Gusteau: no offers here. Open your ICA store's offers page first.");
    return;
  }
  const form = document.createElement("form");
  form.method = "post";
  form.action = ACTION;
  form.target = "_blank";
  const fields = [["offers", JSON.stringify({ weeklyOffers: offers })], ["page", location.href]];
  for (const [name, value] of fields) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    form.append(input);
  }
  document.body.append(form);
  form.submit();
  form.remove();
})();
"""


def bookmarklet(base_url: str) -> str:
    """The bookmarklet as a ``javascript:`` address, posting to Gusteau at ``base_url``."""
    action = '"' + base_url.rstrip("/") + IMPORT_PATH + '"'
    code = _SOURCE.replace("ACTION", action)
    # One line: drop indentation and line breaks. The source has no comments and every
    # statement ends in ; or a brace, so this cannot join two statements.
    return "javascript:" + re.sub(r"\n\s*", "", code.strip())
