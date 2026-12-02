/* market_lib.js - turns the public answers of Okala, Snapp Market and Digikala into the same small
 * "offer" records and aggregates them per brand.  The SAME rules are implemented in Python in
 * app/intelligence/brand_market.py; tests/test_v2_brand_market.py checks that both give equal numbers.
 *
 * Used in two places:
 *   - node (parity test), and
 *   - the browser console of the site itself (scripts/browser_collect.md explains how): on a day when
 *     the Python collector cannot run, the same answers the site loads for any shopper can be read
 *     from its own page, anonymously, with the same 5 s pause between requests.
 * Nothing here logs in, sends cookies, or tries to get around a block.
 */
(function (root) {
  "use strict";
  const DIG = { "۰": 0, "۱": 1, "۲": 2, "۳": 3, "۴": 4, "۵": 5, "۶": 6, "۷": 7, "۸": 8, "۹": 9,
                "٠": 0, "١": 1, "٢": 2, "٣": 3, "٤": 4, "٥": 5, "٦": 6, "٧": 7, "٨": 8, "٩": 9 };

  function norm(s) {
    return String(s == null ? "" : s)
      .replace(/[۰-۹٠-٩]/g, (c) => String(DIG[c]))
      .replace(/[٫]/g, ".").replace(/[،٬]/g, ",")
      .replace(/ي/g, "ی").replace(/ك/g, "ک")
      .replace(new RegExp("[\\u200c\\u200f\\u200e]", "g"), " ")
      .replace(/\s+/g, " ").trim();
  }

  // canonical name -> aliases (whole words, after norm()). The brand FIELD of a site always wins over this list.
  const BRANDS = [
    ["اکتیو", ["اکتیو", "active"]],
    ["پرسیل", ["پرسیل", "persil"]], ["امو", ["امو", "emo"]], ["سافتلن", ["سافتلن", "softlan"]],
    ["تست", ["تست", "test"]], ["کامفورت", ["کامفورت", "comfort"]], ["تاژ", ["تاژ", "taj"]],
    ["آریل", ["آریل", "ariel"]], ["سپید", ["سپید"]], ["فیروز", ["فیروز"]],
    ["مای بیبی", ["مای بیبی"]], ["پینو بیبی", ["پینو بیبی"]], ["بوژنه", ["بوژنه"]],
    ["گلرنگ", ["گلرنگ"]], ["بینگو", ["بینگو"]], ["هوم پلاس", ["هوم پلاس"]],
    ["برف", ["سوپر برف", "برف"]], ["استونیش", ["استونیش"]], ["رافونه", ["رافونه"]],
    ["گلنار", ["گلنار"]], ["کالگون", ["کالگون"]], ["پورکس", ["پورکس", "purex"]],
    ["ورنل", ["ورنل", "vernel"]], ["دامستوس", ["دامستوس", "دومستوس"]], ["هوم کر", ["هوم کر"]], ["پریل", ["پریل"]],
    ["ژاول", ["ژاول"]], ["سان کلین", ["سان کلین"]], ["ایزی", ["ایزی"]],
    ["ونیش", ["ونیش", "vanish"]], ["یوموش", ["یوموش"]], ["لنور", ["لنور", "lenor"]], ["نویتکس", ["نویتکس"]],
    ["دورتو", ["دورتو"]], ["دوسی", ["دوسی"]], ["بابلینی", ["بابلینی"]], ["جانسون", ["جانسون"]],
    ["فینیش", ["فینیش", "finish"]], ["فیری", ["فیری", "fairy"]], ["لوفانته", ["لوفانته"]], ["تاو پاک", ["تاو پاک", "تاوپاک"]],
    ["فست دراپ", ["فست دراپ"]], ["کلارو", ["کلارو"]], ["خاکستر", ["خاکستر"]], ["تمنا", ["تمنا"]],
    ["سیف", ["سیف"]], ["من", ["من"]], ["صاف", ["صاف"]], ["کاسپین", ["کاسپین"]], ["پور چوز", ["پور چوز", "پورچوز"]],
    ["الترا کلین راشا", ["الترا کلین راشا"]], ["آسور", ["آسور"]], ["وایتکس", ["وایتکس"]], ["اسپروکس", ["اسپروکس"]],
    ["درماکلین", ["درماکلین"]], ["هندولوژی", ["هندولوژی"]], ["باما", ["باما", "bama"]], ["اوک شاین", ["اوک شاین"]],
    ["اوه", ["اوه"]], ["شون", ["شون"]], ["داو", ["داو", "dove"]], ["لوکس", ["لوکس", "lux"]], ["پرژک", ["پرژک"]],
    ["کلییر", ["کلییر", "clear"]], ["مای", ["مای"]], ["بیول", ["بیول"]], ["صحت", ["صحت"]], ["فولیکا", ["فولیکا"]],
    ["مورینگا امو", ["مورینگا امو"]], ["ویتاپلکس", ["ویتاپلکس"]], ["ماکسیمیلیان", ["ماکسیمیلیان"]],
    ["بیوکسین", ["بیوکسین"]], ["پرایم", ["پرایم"]], ["سینره", ["سینره"]], ["سریتا", ["سریتا"]], ["لپیور", ["لپیور"]],
    ["هیدرودرم", ["هیدرودرم"]], ["دیپ سنس", ["دیپ سنس"]], ["ایروکس", ["ایروکس"]], ["بیبی لند", ["بیبی لند"]],
    ["سیوند", ["سیوند"]], ["لاوسی", ["لاوسی"]], ["الوینا", ["الوینا"]], ["نیوآ", ["نیوآ", "نیوا", "nivea"]],
    ["رکسونا", ["رکسونا"]], ["لافارر", ["لافارر"]], ["پاپیا", ["پاپیا"]], ["فول تایم", ["فول تایم"]], ["تنو", ["تنو"]],
    ["کیولین", ["کیولین"]], ["چشمک", ["چشمک"]], ["دافی", ["دافی"]], ["بیوتی سکرت", ["بیوتی سکرت"]],
    ["کوپاکلین", ["کوپاکلین"]], ["بی تا", ["بی تا"]], ["دنیم", ["دنیم"]], ["مانا", ["مانا"]], ["مالوچسکا", ["مالوچسکا"]],
    ["لروکس", ["لروکس"]], ["لطیفه", ["لطیفه"]], ["رخشا", ["رخشا"]], ["سانلایت", ["سانلایت"]],
  ];
  const ALIAS = [];
  BRANDS.forEach(([c, al]) => al.forEach((a) => ALIAS.push([c, " " + norm(a).toLowerCase() + " "])));
  ALIAS.sort((a, b) => b[1].length - a[1].length);
  const MISC = new Set(["متفرقه", "سایر", "نامشخص", "بدون برند", "other", ""]);
  const OWN = "اکتیو";
  /** brand of an offer: the site's own brand field if it has one, else the brand named in the title. */
  function brandOf(field, title) {
    let f = norm(field).replace(/^\d+\s+/, "");
    if (f && !MISC.has(f)) {
      for (const [c, a] of ALIAS) if ((" " + f.toLowerCase() + " ") === a) return c;
      return f;
    }
    const t = " " + norm(title).toLowerCase() + " ";
    const hits = ALIAS.filter(([, a]) => t.includes(a)).map(([c]) => c);
    const others = hits.filter((c) => c !== OWN);
    // "اکتیو امو" is Emo's product: another brand's name beats the word "active"
    if (others.length) return others[0];
    return hits.length ? OWN : "سایر/نامشخص";
  }

  /** add [[brand, [aliases], origin?], ...] learned elsewhere (market_checks/brand_lexicon.json); same ordering as the Python version. */
  function addLexicon(entries) {
    const known = {};
    BRANDS.forEach(([c, al]) => { known[c] = al; });
    let added = 0;
    entries.forEach((e) => {
      const c = e[0], al = e[1];
      const have = new Set((known[c] || []).map((a) => norm(a).toLowerCase()));
      const fresh = al.filter((a) => !have.has(norm(a).toLowerCase()));
      if (!fresh.length) return;
      added += fresh.length;
      if (known[c]) known[c].push.apply(known[c], fresh); else { known[c] = fresh.slice(); BRANDS.push([c, known[c]]); }
    });
    ALIAS.length = 0;
    BRANDS.forEach(([c, al]) => al.forEach((a) => ALIAS.push([c, " " + norm(a).toLowerCase() + " "])));
    ALIAS.sort((a, b) => b[1].length - a[1].length);
    return added;
  }

  /** size in kg or litre and pack count from a title; null when it cannot be read. */
  function parseSize(title) {
    const t = norm(title).toLowerCase();
    const m = t.match(/(\d+(?:\.\d+)?)\s*(کیلوگرمی|کیلوگرم|کیلویی|کیلو|گرمی|گرم|لیتری|لیتر|میلی ?لیتری|میلی ?لیتر|ml|cc|kg|g)(?![a-zا-ی])/);
    if (!m) return null;
    const v = parseFloat(m[1]);
    const u = m[2];
    let amt;
    if (/^(کیلو|kg)/.test(u)) amt = v;
    else if (/^(میلی|ml|cc)/.test(u)) amt = v / 1000;
    else if (/^(لیتر)/.test(u)) amt = v;
    else amt = v / 1000;                       // grams
    if (!(amt > 0) || amt > 50) return null;
    const p = t.match(/بسته\s*(\d+)\s*ع+د+ی/) || t.match(/(\d+)\s*(?:ع+د+ی|تایی)/);
    const pack = p ? Math.max(1, Math.min(parseInt(p[1], 10), 24)) : 1;
    return { amt: amt, pack: pack };
  }
  function unitPrice(sale, title) {
    const s = parseSize(title);
    return s && sale > 0 ? sale / (s.amt * s.pack) : null;
  }

  /** what kind of product a title is: comparisons only make sense inside one kind. */
  // Things the shops put on the same shelf that are not detergents: they have no league (same rule as app/intelligence/brand_market.py).
  const NOT_DETERGENT = new RegExp(
    "حشره ?کش|سوسک ?کش|مورچه|پشه ?کش|عنکبوت ?کش|بید ?کش|ضد ?بید|نفتالین|موش ?کش" +
    "|خوشبو ?کننده (?:هوا|خودرو|ماشین|کمد|عروسکی|کارتی|لباس)(?!.*نرم ?کننده)|یدک خوشبو|ژل خوشبو|محلول خوشبو|بوگیر|(?:^| )عود(?: |$)|چوبین عود" +
    "|(?:^| )(?:پد|سیم|اسکاچ|ابر|اسفنج|لیف|فرچه|دستکش)(?: |$)|ابر و سیم|شیشه ?شوی دسته|(?:^| )جارو(?: |$)" +
    "|میکرو ?فایبر|دستمال (?:جادویی|مرطوب|نظافت|آبگیری|نانو|محافظ رنگ|جذب رنگ)|colour catcher");
  function kindOf(title) {
    const t = norm(title);
    if (NOT_DETERGENT.test(t.toLowerCase())) return "other";
    if (/ظرف ?شویی|شوینده ظروف/.test(t)) return "dish";
    if (/شامپو/.test(t)) {
      if (/فرش|موکت|مبل|خودرو|ماشین/.test(t)) return "surface";
      if (/کودک|نوزاد|بچه|بیبی|baby/i.test(t)) return "baby_shampoo";
      return /شامپو بدن|شامپو صورت|صورت و بدن|ژل دوش|حمام|body/i.test(t) ? "body_shampoo" : "hair_shampoo";
    }
    if (/دستمال/.test(t)) return "tissue";
    if (/دست ?شویی|صابون مایع|فوم دست/.test(t)) return "hand_wash";
    if (/ضد ?عفونی ?کننده (?:فوری )?دست|ژل ضد ?عفونی|(?:اسپری|محلول) ضد ?عفونی ?کننده دست/.test(t)) return "sanitiser";
    if (/کاندیشنر|conditioner/i.test(t) || (/نرم ?کننده/.test(t) && /(?:^| )(?:مو|موی|موها|موهای)(?: |$)/.test(t))) return "hair_conditioner";
    if (/نرم ?کننده|(?:خوشبو ?کننده|گرانول خوشبو).*(?:لباس|حوله|پارچه|رخت)/.test(t) && !/حاوی نرم ?کننده/.test(t)) return "softener";   // «مایع لباسشویی حاوی نرم‌کننده» stays a laundry liquid
    if (/لکه ?بر/.test(t)) return "stain";
    if (/کپسول|قرص|(?:^| )پاد(?: |$)|ژل کپسول/.test(t)) return "pods";
    if (/پودر/.test(t)) return "powder";
    if (/مایع/.test(t) && /لباس ?شویی|ماشینی|(?:تیره|رنگین|مشکی|مشکین) ?شوی/.test(t)) return /کودک|نوزاد|بیبی|baby/i.test(t) ? "liquid_baby" : "liquid";
    if (/صابون(?!ی)/.test(t)) return "soap";                                  // bar soap («صابون مایع» is hand_wash above; «رشته صابونی» is a powder)
    if (/جرم ?گیر|سفید ?کننده|لوله ?باز ?کن|توالت|سرویس بهداشتی|وایتکس|ژاول|رسوب/.test(t)) return "toilet";
    if (/اسپری|شیشه ?پاک|شیشه ?شوی|پاک ?کننده|چند ?منظوره|سطوح|تمیز ?کننده|چربی ?بر|فرش/.test(t)) return "surface";
    return "other";
  }

  const num = (v) => (typeof v === "number" && isFinite(v) ? v : (v === null || v === undefined || v === "" || typeof v === "boolean" ? null : (isFinite(Number(v)) ? Number(v) : null)));
  function offer(brand, title, sale, list, av, rank, store) {
    if (list != null && sale != null && list <= sale) list = null;        // never invent a discount
    return { brand: brand, title: title || "", sale: sale, list: list, av: av, rank: rank, store: store == null ? null : String(store),
             unit: unitPrice(sale, title), kind: kindOf(title) };
  }

  // ---------------------------------------------------------------- parsers (answer object -> offers)
  function parseOkala(doc) {                    // prices are RIAL -> toman
    if (!doc || doc.success === false || !Array.isArray(doc.data)) throw new Error("okala: unexpected answer");
    const brands = {};
    (doc.brands || []).forEach((b) => { if (num(b.legacyId) != null) brands[Math.trunc(b.legacyId)] = b.name; });
    const out = [];
    doc.data.forEach((e) => {
      const st = e.store || {};
      (e.products || []).forEach((p, i) => {
        const okp = num(p.okPrice), pr = num(p.price);
        let sale = okp > 0 ? okp / 10 : null, ref = pr > 0 ? pr / 10 : null;
        if (sale == null && ref != null) sale = ref;
        const hq = p.hasQuantity;
        const av = typeof hq === "boolean" ? (hq ? "in" : "out") : (num(p.quantity) > 0 ? "in" : "?");
        const bid = num(p.brandId);
        const brand = brandOf(bid != null ? brands[Math.trunc(bid)] : "", p.name);
        out.push(offer(brand, (p.name || "").trim(), sale, ref, av, i + 1, p.storeId != null ? p.storeId : st.storeId));
      });
    });
    return out;
  }
  function parseSnapp(doc, page) {              // price = before discount, discount = amount off; toman
    if (!doc || doc.status === false || !Array.isArray(doc.items)) throw new Error("snapp: unexpected answer");
    const size = num((doc.pagination || {}).size) || 50;
    return doc.items.map((x, i) => {
      const price = num(x.price), off = num(x.discount) || 0;
      const ref = price > 0 ? price : null;
      let sale = ref != null && off >= 0 && off < ref ? ref - off : ref;
      let list = sale === ref ? null : ref;
      const t = (x.title || "").trim();
      return offer(brandOf("", t), t, sale, list, "?", (page || 0) * size + i + 1, null);
    });
  }
  function dkProduct(p, rank) {                 // Digikala product object; prices are RIAL -> toman
    const v = (p.default_variant && !Array.isArray(p.default_variant)) ? p.default_variant : {};
    const pr = v.price || {};
    const s = num(pr.selling_price), r = num(pr.rrp_price);
    const sale = s > 0 ? s / 10 : null, ref = r > 0 ? r / 10 : null;
    const st = String(p.status || "").toLowerCase();
    const av = st === "marketable" ? "in" : (st ? "out" : "?");
    const title = (p.title_fa || p.title_en || "").trim();
    const o = offer(brandOf((p.data_layer || {}).brand, title), title, sale, ref, av, rank, null);
    o.stock = num(v.marketable_stock);
    return o;
  }
  function dkSponsored(data) {
    const b = ((data.advertisement || {}).sponsored_brands || {}).brand;
    return b ? (b.title_fa || b.title_en || null) : null;
  }
  function parseDigikalaSearch(doc, offset) {   // /discovery/api/v1/search : data.products
    const d = doc && doc.data;
    if (!d || !Array.isArray(d.products)) throw new Error("digikala: unexpected search answer");
    return { offers: d.products.map((p, i) => dkProduct(p, (offset || 0) + i + 1)), total: num((d.pager || {}).total_items) || num(d.total_hits),
             sponsored: dkSponsored(d) };
  }
  function parseDigikalaCategory(doc, offset) { // /discovery/api/v2/categories/<slug>/products : widgets[0].data.widgets[].data
    const w = doc && doc.data && Array.isArray(doc.data.widgets) ? doc.data.widgets.find((x) => x.type === "vertical_product_listing") : null;
    if (!w || !w.data || !Array.isArray(w.data.widgets)) throw new Error("digikala: unexpected category answer");
    const prods = w.data.widgets.filter((x) => x && x.data && x.data.id != null).map((x) => x.data);
    return { offers: prods.map((p, i) => dkProduct(p, (offset || 0) + i + 1)), total: num((w.data.pager || {}).total_items),
             sponsored: dkSponsored(w.data) };
  }

  // ---------------------------------------------------------------- aggregation
  function median(a) {
    const v = a.filter((x) => x != null && isFinite(x)).sort((x, y) => x - y);
    if (!v.length) return null;
    const m = v.length >> 1;
    return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
  }
  const r0 = (x) => (x == null ? null : Math.round(x));
  const r1 = (x) => (x == null ? null : Math.round(x * 10) / 10);

  /** per-brand numbers for one list of offers (one category shelf, or the first results of one search). */
  function aggregate(offers) {
    const by = {};
    offers.forEach((o) => { (by[o.brand] = by[o.brand] || []).push(o); });
    const brands = {};
    Object.keys(by).forEach((b) => {
      const L = by[b];
      const disc = L.filter((o) => o.list != null && o.sale != null && o.list > o.sale);
      brands[b] = {
        n: L.length,
        products: new Set(L.map((o) => norm(o.title))).size,
        stores: new Set(L.map((o) => o.store).filter((s) => s != null)).size,
        disc: disc.length,
        disc_pct: r1(median(disc.map((o) => 100 * (o.list - o.sale) / o.list))),
        sale_med: r0(median(L.map((o) => o.sale))),
        unit_med: r0(median(L.map((o) => o.unit))),
        unit_n: L.filter((o) => o.unit != null).length,
        in_n: L.filter((o) => o.av === "in").length,
        out_n: L.filter((o) => o.av === "out").length,
        rank_best: Math.min.apply(null, L.map((o) => o.rank)),
        rank_med: r1(median(L.map((o) => o.rank))),
        top10: L.filter((o) => o.rank <= 10).length,
      };
    });
    return { n: offers.length, stores: new Set(offers.map((o) => o.store).filter((s) => s != null)).size, brands: brands };
  }
  const KINDS = ["liquid", "liquid_baby", "powder", "softener", "pods", "dish", "hand_wash", "surface", "toilet", "body_shampoo", "hair_shampoo", "baby_shampoo", "tissue", "hair_conditioner", "sanitiser", "soap"];
  /** whole list + the same numbers inside each product kind. */
  function aggregateAll(offers) {
    const out = aggregate(offers);
    out.kinds = {};
    KINDS.forEach((k) => { const L = offers.filter((o) => o.kind === k); if (L.length) out.kinds[k] = aggregate(L); });
    out.kind_counts = {};
    offers.forEach((o) => { out.kind_counts[o.kind] = (out.kind_counts[o.kind] || 0) + 1; });
    return out;
  }
  /** the brand's own products: one line per title with price spread over stores. */
  function productsOf(offers, brand) {
    const g = {};
    offers.filter((o) => o.brand === brand).forEach((o) => { (g[norm(o.title)] = g[norm(o.title)] || []).push(o); });
    return Object.keys(g).map((t) => {
      const L = g[t];
      const disc = L.filter((o) => o.list != null && o.sale != null && o.list > o.sale);
      return { title: t, n: L.length, stores: new Set(L.map((o) => o.store).filter((s) => s != null)).size,
               sale_min: r0(Math.min.apply(null, L.map((o) => o.sale).filter((x) => x != null))),
               sale_med: r0(median(L.map((o) => o.sale))),
               sale_max: r0(Math.max.apply(null, L.map((o) => o.sale).filter((x) => x != null))),
               disc: disc.length, unit: r0(median(L.map((o) => o.unit))),
               in_n: L.filter((o) => o.av === "in").length, out_n: L.filter((o) => o.av === "out").length,
               rank_best: Math.min.apply(null, L.map((o) => o.rank)) };
    }).sort((a, b) => b.n - a.n || a.title.localeCompare(b.title));
  }
  /** what the brand list is learned from: every brand name the shop wrote, and the titles whose brand stayed unknown. */
  function evidence(offers, top) {
    const names = {}, unk = {};
    offers.forEach((o) => {
      names[o.brand] = (names[o.brand] || 0) + 1;
      if (o.brand === "سایر/نامشخص") { const k = norm(o.title) + "\u0000" + o.kind; unk[k] = (unk[k] || 0) + 1; }
    });
    const rows = Object.entries(unk).sort((a, b) => b[1] - a[1]);
    return { brands: Object.fromEntries(Object.entries(names).sort((a, b) => b[1] - a[1])),
             unknown_total: rows.reduce((s, r) => s + r[1], 0), unknown_distinct: rows.length,
             unknown: rows.slice(0, top || 600).map(([k, n]) => { const [t, kind] = k.split("\u0000"); return [t, kind, n]; }) };
  }
  /** first results of a search in order: [[rank, brand, sale]] */
  function topOf(offers, k) {
    return offers.slice().sort((a, b) => a.rank - b.rank).slice(0, k || 10).map((o) => [o.rank, o.brand, o.sale == null ? null : Math.round(o.sale)]);
  }

  root.MK = { norm: norm, brandOf: brandOf, offer: offer, addLexicon: addLexicon, evidence: evidence, parseSize: parseSize, unitPrice: unitPrice, parseOkala: parseOkala, parseSnapp: parseSnapp,
              parseDigikalaSearch: parseDigikalaSearch, parseDigikalaCategory: parseDigikalaCategory, aggregate: aggregate, aggregateAll: aggregateAll, kindOf: kindOf, KINDS: KINDS,
              productsOf: productsOf, topOf: topOf, median: median, OWN: OWN, BRANDS: BRANDS };
})(typeof window !== "undefined" ? window : globalThis);
