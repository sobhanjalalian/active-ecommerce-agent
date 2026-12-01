# Test fixtures
- `digikala/*.json`: synthetic (Digikala refused anonymous access; shape assumed).
- `okala/nearby_textile_detergent.json`: trimmed from a real anonymous answer of
  apigateway.okala.com/api/unicorn/v2/products/nearby (2026-12-01): 2 of 34 stores, a few products each.
  One edit: in the second store the last product's stock was set to 0 to exercise the out-of-stock path.
- `snappmarket/laundry_page0.json`, `snappmarket/suggest.json`: trimmed from real anonymous answers of
  svc.snapp.market (2026-12-01); image lists shortened.
