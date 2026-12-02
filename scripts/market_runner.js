/* market_runner.js - runs the daily checks from the console of the site's own page (see market_lib.js).
 * Anonymous (no cookies), one request every 5 s, stops at the first 401/403, never retries around a block.
 * Result: window.__MK.out  (same JSON the Python collector writes for that platform), progress: window.__MK.state
 */
(function () {
  "use strict";
  const MK = window.MK;
  const FIELDS = ["n", "products", "stores", "disc", "disc_pct", "sale_med", "unit_med", "unit_n", "in_n", "out_n", "rank_best", "rank_med", "top10"];
  const PFIELDS = ["title", "n", "stores", "sale_min", "sale_med", "sale_max", "disc", "unit", "in_n", "out_n", "rank_best"];
  const KW = ["مایع لباسشویی", "مایع لباسشویی کودک", "پودر لباسشویی", "نرم کننده", "مایع ظرفشویی", "مایع دستشویی", "شامپو بدن", "شامپو مو", "اکتیو", "مایع لباسشویی اکتیو", "مایع لباسشویی مشکی"];
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const S = (window.__MK = { state: "idle", log: [], out: null, last: 0 });

  async function get(url) {
    const wait = 5000 - (Date.now() - S.last);
    if (wait > 0) await sleep(wait);
    for (let a = 1; a <= 3; a++) {
      S.last = Date.now();
      let r;
      try { r = await fetch(url, { credentials: "omit" }); } catch (e) { r = null; }
      if (r && r.status === 200) return r.json();
      if (r && (r.status === 401 || r.status === 403)) throw new Error("HTTP " + r.status + " (access needs authorisation): stopped");
      if (r && r.status >= 400 && r.status < 500 && r.status !== 429) throw new Error("HTTP " + r.status + " " + url);
      await sleep(Math.min(60000, 2000 * Math.pow(2, a)));       // 429 / 5xx / network: back off, then try again
    }
    throw new Error("gave up: " + url);
  }
  const pick = (b) => FIELDS.map((f) => b[f]);
  function compact(agg, keep) {
    const rows = Object.entries(agg.brands).sort((a, b) => b[1].n - a[1].n);
    const out = {};
    rows.forEach(([name, v], i) => { if (i < keep || name === MK.OWN || name === "سایر/نامشخص") out[name] = pick(v); });
    return { n: agg.n, stores: agg.stores, brands: out, brands_total: rows.length };
  }
  function scope(offers, extra) {
    const all = MK.aggregateAll(offers);
    const kinds = {};
    MK.KINDS.forEach((k) => { if (all.kinds[k]) kinds[k] = compact(all.kinds[k], 8); });
    return Object.assign({ n: all.n, stores: all.stores, kind_counts: all.kind_counts, brands: compact(all, 14).brands, brands_total: Object.keys(all.brands).length, kinds: kinds }, extra || {});
  }
  function kwScope(offers, extra) {          // a search: who is in the first results
    const all = MK.aggregate(offers);
    const rows = Object.entries(all.brands).sort((a, b) => a[1].rank_best - b[1].rank_best);
    const brands = {};
    rows.slice(0, 8).forEach(([n, v]) => (brands[n] = [v.n, v.rank_best, v.rank_med, v.sale_med, v.unit_med, v.disc]));
    if (!brands[MK.OWN] && all.brands[MK.OWN]) { const v = all.brands[MK.OWN]; brands[MK.OWN] = [v.n, v.rank_best, v.rank_med, v.sale_med, v.unit_med, v.disc]; }
    return Object.assign({ n: all.n, brands: brands, top: MK.topOf(offers, 10) }, extra || {});
  }

  // What is read on each site: every listing is one public category page of the site; the offers of all of them
  // are pooled and sorted into product kinds by their titles (MK.kindOf).  Same list as market_checks/daily.json.
  const SRC = {
    okala: ["textile-detergent", "dishwashing-detergents", "house-and-bathroom-cleaning", "wc-hygiene", "kitchen-hygiene", "body-hygiene", "hair-care", "napkin-tissue-paper"],
    snappmarket: [["laundry-detergent", 6], ["dish-washing", 6], ["hand-wash-liquid", 4], ["household-cleaning", 5], ["toilet-cleaning", 6], ["tissues-toilet-paper", 4]],
    snappmarket_search: ["شامپو بدن", "شامپو مو", "شامپو کودک"],
    digikala: [["clothes-detergents", 8], ["dishes-detergents", 8], ["surface-cleaner", 6], ["washing-liquid", 6], ["body-shampoo", 5], ["hair-shampoo", 5], ["baby-shampoo", 3], ["tissue-paper", 3]],
  };
  const prods = (offers) => MK.productsOf(offers, MK.OWN).slice(0, 45).map((p) => PFIELDS.map((f) => p[f]));
  const PLAT = {
    async okala() {
      const B = "https://apigateway.okala.com/api/unicorn/v2/products/nearby?slug=", P = "&lat=35.737156785003556&lon=51.41540956014044";
      let offers = [], src = [];
      const open = {};   // storeId -> is the store inside its opening hours right now (the shop lists only the nearest stores, and which ones appear changes over the day)
      for (const slug of SRC.okala) {
        const doc = await get(B + slug + P);
        const o = MK.parseOkala(doc); src.push([slug, o.length]); offers = offers.concat(o);
        (doc.data || []).forEach((e) => { const s = e.store || {}; if (s.storeId != null) open[s.storeId] = !!s.hasActiveOperatingHour; });
      }
      const store_meta = { collected_at: new Date().toISOString(), stores_listed: Object.keys(open).length, stores_open: Object.values(open).filter(Boolean).length };
      return { platform: "okala", location: [35.737157, 51.41541], store_meta: store_meta, scopes: { category: scope(offers, { slug: SRC.okala.join(","), sources: src }) }, active_products: prods(offers), evidence: MK.evidence(offers) };
    },
    async snappmarket() {
      const B = "https://svc.snapp.market", P = "&lat=35.773643&long=51.418311";
      let offers = [], src = [], laundry = null;
      for (const [sub, pages] of SRC.snappmarket) {
        let part = [], total = null;
        for (let p = 0; p < pages; p++) {
          const d = await get(B + "/express-search/v1/pb/products?product_grouping_enabled=false&category_slug=tissues-household-cleaning&sub_category_slug=" + sub + "&filters=[]&brand_ids=[]&page=" + p + "&size=50" + P);
          const o = MK.parseSnapp(d, p); total = d.total || total; part = part.concat(o);
          if (o.length < 50) break;
        }
        src.push([sub, part.length, total]); offers = offers.concat(part);
      }
      for (const q of SRC.snappmarket_search) {
        let part = [], total = null;
        for (let p = 0; p < 5; p++) {
          const d = await get(B + "/mobile/v3/product-vendors/search?product_grouping_enabled=false&page=" + p + "&query=" + encodeURIComponent(q) + "&superType[]=4&size=10" + P);
          part = part.concat(MK.parseSnapp(d, p)); total = d.total || total;
        }
        src.push(["search:" + q, part.length, total]); offers = offers.concat(part);
      }
      const scopes = { category: scope(offers, { slug: SRC.snappmarket.map((x) => x[0]).join(","), sources: src }) };
      for (const q of KW) {
        let o = [];
        for (let p = 0; p < 3; p++) {
          const d = await get(B + "/mobile/v3/product-vendors/search?product_grouping_enabled=false&page=" + p + "&query=" + encodeURIComponent(q) + "&superType[]=4&size=10" + P);
          o = o.concat(MK.parseSnapp(d, p)); if (p === 0) scopes["kw:" + q] = { total: d.total };
        }
        Object.assign(scopes["kw:" + q], kwScope(o));
      }
      const sug = [];
      for (const q of ["مایع لباسشویی", "اکتیو"]) {
        const d = await get(B + "/mobile/v3/search/suggest?product_grouping_enabled=false&query=" + encodeURIComponent(q) + "&source=2" + P);
        sug.push({ q: q, words: d.suggested_keywords || d.top_keywords || [] });
      }
      return { platform: "snappmarket", location: [35.773643, 51.418311], scopes: scopes, active_products: prods(offers), suggestions: sug, evidence: MK.evidence(offers) };
    },
    async digikala() {
      const A = "https://api.digikala.com/discovery/api/";
      let offers = [], src = [], spons = {};
      for (const [slug, pages] of SRC.digikala) {
        let part = [], total = null;
        for (let p = 1; p <= pages; p++) {
          const r = MK.parseDigikalaCategory(await get(A + "v2/categories/" + slug + "/products?columns_per_page=2&page=" + p), part.length);
          part = part.concat(r.offers); total = r.total || total; if (r.sponsored && !spons[slug]) spons[slug] = r.sponsored;
          if (!r.offers.length) break;
        }
        src.push([slug, part.length, total]); offers = offers.concat(part);
      }
      const scopes = { category: scope(offers, { slug: SRC.digikala.map((x) => x[0]).join(","), sources: src, sponsored: spons["clothes-detergents"] || null, sponsored_by_category: spons }) };
      for (const q of KW) {
        let o = [], sp = null, tot = null;
        for (let p = 1; p <= 2; p++) {
          const r = MK.parseDigikalaSearch(await get(A + "v1/search?q=" + encodeURIComponent(q) + "&page=" + p), o.length);
          o = o.concat(r.offers); sp = sp || r.sponsored; tot = r.total || tot;
        }
        scopes["kw:" + q] = Object.assign(kwScope(o), { total: tot, sponsored: sp });
      }
      return { platform: "digikala", location: null, scopes: scopes, active_products: prods(offers), evidence: MK.evidence(offers) };
    },
  };

  window.__MK.run = function (platform) {
    S.state = "running"; S.out = null; S.error = null; S.started = new Date().toISOString();
    PLAT[platform]().then((o) => { o.observed_at = new Date().toISOString(); o.fields = FIELDS; o.product_fields = PFIELDS; S.out = o; S.state = "done"; })
      .catch((e) => { S.error = String(e && e.message || e); S.state = "failed"; });
    return "started";
  };
})();
