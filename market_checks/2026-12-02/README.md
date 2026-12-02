# Brand collection, 2 Dec 2026

Real public data of **all Active categories** (laundry, dish, hand wash, surface and glass, toilet and bleach,
softener, body / hair / baby shampoo, tissue) on Okala, Snapp Market and Digikala (no login, polite requests,
5 s between requests). Used by the page «وضعیت برند و بازار». Outside the graded demo.

| File | Content |
|---|---|
| `brands-okala.json` | 2625 offers, 60 brands, 33 shops near one point in Tehran (8 category slugs, about 12 items per shop per slug) |
| `brands-snappmarket.json` | 1648 offers, 67 brands read from the product names, one point in Tehran (6 sub-categories + 3 shampoo searches); 11 search phrases and suggestions |
| `brands-digikala.json` | 927 offers, 203 brands (8 category listings); 11 search phrases; sponsored slot per category |

Prices are in toman. Collected from a normal browser tab with `scripts/market_runner.js` (the PC-side script
`python -m app.connectors.daily_collect run` gives the same shape). Repeat every day to build the history.
Snapp Market has no brand field, so its brand comes from the product name: read its rows as approximate.

## Correction on 2 Dec 2026 (after the first save)

Active makes no tissue paper (not in the official catalogue, confirmed by the owner). One Okala listing and one Snapp
Market listing that only carry the word «اکتیو» in a tissue title were counted as Active. They were moved to
«سایر/نامشخص» in the saved files (counts, discount and stock counts and the product list); medians and the shop count
of the "all" row were left as saved (one offer in about 290 and 116). From the next collection the rule
`NOT_ACTIVE_KINDS` (Python and `scripts/market_lib.js`) does this itself.
