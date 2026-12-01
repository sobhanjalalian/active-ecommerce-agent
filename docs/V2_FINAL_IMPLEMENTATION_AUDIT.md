# گزارش ممیزی مستقل پیاده‌سازی نهایی — Active Ecommerce Agent V2

> تاریخ ممیزی: ۲۰۲۶-۱۲-۰۱ · نوع: ممیزی فقط‌خواندنی (هیچ کد، تست، معماری یا داده‌ی مخزن تغییر نکرد؛ همه‌ی اجراها روی یک **کپی** در `/tmp` انجام شد) · محیط: سندباکس لینوکس، Python 3.x، بدون اینترنت به پلتفرم‌ها، بدون Docker و PostgreSQL

## ۱. خلاصه‌ی اجرایی

**نتیجه‌ی کوتاه:** V2 یک **نمونه‌ی نمایشی/آزمایشی قابل دفاع** است: خط لوله‌ی «ورود داده ← اعتبارسنجی/قرنطینه ← تشخیص پروموشن و رعایت سقف تخفیف ← پیشنهاد عامل ← تأیید انسانی ← حسابرسی» و «بهینه‌ساز بودجه‌ی مقید» واقعاً اجرا و آزمون شدند. اما **بخش مهمی از آنچه در شرح پروژه خواسته شده هنوز وجود ندارد** (پایش جایگاه‌های رسانه‌ای، رتبه‌ی کلیدواژه، Cross-sell، تطبیق کالا در V2، KPIهای کسب‌وکاری، RBAC) و **هیچ داده‌ی زنده‌ی واقعی** در هیچ آزمونی مصرف نشده است.

| شاخص | مقدار |
|---|---|
| پوشش پیاده‌سازی (Implementation Coverage) | **69.8٪** |
| پوشش راستی‌آزمایی‌شده (Verified Coverage) | **57.1٪** |
| تعداد نیازمندی‌های سنجیده‌شده / مجموع وزن | 50 / 81 |
| تست‌های خودکار | **214 Passed، 0 Failed، 0 Skipped، 1 Not Executed** (آزمون live) |
| سناریوهای E2E (۸ سناریو، 50 بررسی) | 37 PASS · 1 NOTE · 3 PARTIAL · 8 NOT_IMPLEMENTED · 1 BLOCKED · 0 FAIL |
| سطح آمادگی | **Demo Ready / Internal Testing**؛ نه Pilot و نه Production |

**محدودیت‌های صریح این ممیزی**

* «Master Prompt» پیشین در دسترس من نبود. مبنای مقایسه: خلاصه‌ی نیازمندی‌هایی که خود کاربر در پروژه گفته، `docs/V2_GAP_ANALYSIS.md` و فهرست بخش‌های A–R همین پرامپت ممیزی. اگر Master Prompt قبلی نیازمندی دیگری داشته باشد، در ماتریس نیامده است.
* هیچ درخواست زنده به دیجی‌کالا/اوکالا/اسنپ‌مارکت زده نشد (Blocked by External Access). کلکتورها با `httpx.MockTransport` آزموده شده‌اند ⇒ برچسب **SIMULATED**، نه LIVE. فایل‌های تست اوکالا و اسنپ‌مارکت از پاسخ‌های ناشناس واقعیِ ۲۰۲۶-۱۲-۰۱ بریده شده‌اند؛ **فایل‌های دیجی‌کالا ساختگی‌اند** (دیجی‌کالا دسترسی ناشناس را رد کرد و شکل پاسخ فرض شده) و تجزیه‌گر دیجی‌کالا هرگز روی پاسخ واقعی آزموده نشده.
* PostgreSQL، Docker build و آزمون مرورگر/UI در این ممیزی اجرا نشد (Not Executed). فرانت‌اند فقط build شد (موفق).
* سه بررسی E2E در اجرای اول FAIL شد؛ بررسی علت نشان داد خطای خودِ چک‌های من بود (نام فیلد `approval_status` را اشتباه خوانده بودم، انتظار «۵ ردشده» اشتباه و آستانه‌ی ROAS دلخواه بود). چک‌ها اصلاح و اجرا تکرار شد؛ هیچ تغییری در کد محصول داده نشد. این موضوع را برای شفافیت ثبت می‌کنم.
* هیچ راز واقعی در گزارش یا مخزن دیده نشد (اسکن الگوی کلیدها: صفر مورد).

## ۲. امتیاز کلی و روش محاسبه

وضعیت‌ها: `VERIFIED` (کد + مسیر اجرا + تست/اجرای موفق) · `SIMULATED` (اجرا شده ولی فقط با داده‌ی ساختگی/بازپخش) · `IMPLEMENTED_UNTESTED` · `PARTIAL` · `BLOCKED` · `NOT_IMPLEMENTED` · `FAILED`.

| وضعیت | ضریب پیاده‌سازی | ضریب راستی‌آزمایی | تعداد |
|---|---|---|---|
| VERIFIED | 1 | 1 | 22 |
| SIMULATED | 1 | 0.5 | 4 |
| IMPLEMENTED_UNTESTED | 1 | 0 | 2 |
| PARTIAL | 0.5 | 0.25 | 11 |
| BLOCKED | 0 | 0 | 1 |
| NOT_IMPLEMENTED | 0 | 0 | 10 |
| FAILED | 0 | 0 | 0 |

فرمول: `Coverage = Σ(وزن_i × ضریب_وضعیت_i) ÷ Σ(وزن_i)` با مجموع وزن 81. وزن هر نیازمندی (۱ تا ۳) را خودم بر اساس اهمیت آن برای هدف پروژه تعیین کرده‌ام؛ این قضاوتی ذهنی است و با وزن‌های دیگر عدد تغییر می‌کند (با وزن برابر برای همه‌ی ۵۰ مورد، اعداد ۶۷٫۰٪ و ۵۳٫۵٪ می‌شود؛ یعنی نتیجه‌گیری کیفی تغییر نمی‌کند). در پوشش پیاده‌سازی، SIMULATED یعنی «کد هست و روی داده‌ی بازپخش‌شده کار می‌کند»؛ در پوشش راستی‌آزمایی فقط نصف اعتبار می‌گیرد چون با داده‌ی واقعی دیده نشده است.

## ۳. ماتریس ردیابی نیازمندی‌ها (Requirements Traceability Matrix)

| ID | بخش | نیازمندی | وزن | وضعیت | شواهد | فایل/تابع | نتیجه‌ی تست | کار باقی‌مانده |
|---|---|---|---|---|---|---|---|---|
| A1 | A | بک‌اند FastAPI + لایه‌ی داده با مهاجرت Alembic | 2 | VERIFIED | مهاجرت واقعی در فیکسچر v2_engine برای هر تست اجرا می‌شود؛ ۱۱ جدول ساخته شد | migrations/versions/0001_v2_initial_schema.py; app/db.py | 214 passed | — |
| A2 | A | پشتیبانی PostgreSQL | 1 | IMPLEMENTED_UNTESTED | درایور psycopg و docker-compose هست؛ تست‌ها فقط با SQLite اجرا شدند (V2_TEST_DATABASE_URL تنظیم نشد) | docker-compose.yml; app/db.py:make_engine | Not Executed | اجرای مجموعه‌ی تست روی PostgreSQL |
| A3 | A | استقرار Docker | 1 | IMPLEMENTED_UNTESTED | Dockerfile و compose وجود دارند؛ در این محیط docker نبود و ساخته نشد | Dockerfile; docker-compose.yml | Not Executed | build و healthcheck واقعی |
| A4 | A | زمان‌بندی خودکار جمع‌آوری V2 | 1 | PARTIAL | زمان‌بند درون‌فرایندی فقط pipeline نسخه‌ی ۱ (workbook) را اجرا می‌کند؛ جمع‌آوری کانکتورهای V2 زمان‌بندی نشده | api/main.py:_scheduler → ops.run_pipeline | تست ندارد | اتصال collect_all به زمان‌بند |
| B1 | B | انتزاع کانکتور و وضعیت دسترسی صریح (AVAILABLE/NOT_CONFIGURED/…) | 2 | VERIFIED | هر قابلیت بدون اعتبارنامه وضعیت صریح می‌دهد، داده‌ی ساختگی تولید نمی‌شود؛ سناریوی S6 | app/connectors/base.py, platforms.py | test_v2_connectors 11 + S6 PASS | — |
| B2 | B | کلکتور عمومی دیجی‌کالا (قیمت/پروموشن/جست‌وجو/محصول) | 2 | SIMULATED | fixtureهای دیجی‌کالا ساختگی‌اند (README تست‌ها: دیجی‌کالا دسترسی ناشناس را رد کرد و شکل پاسخ فرض شده)؛ تجزیه‌گر هرگز روی پاسخ واقعی این سایت آزموده نشده و هیچ درخواست زنده‌ای اجرا نشد | app/connectors/digikala_public.py | test_v2_digikala 12 passed؛ live: Not Executed | اجرای تست live با دسترسی شبکه |
| B3 | B | کلکتور عمومی اوکالا | 2 | SIMULATED | fixture بریده‌شده از پاسخ ناشناس واقعی (۲۰۲۶-۱۲-۰۱) + MockTransport؛ زنده اجرا نشد | app/connectors/okala_public.py | test_v2_okala_snappmarket passed؛ live Not Executed | تست live |
| B4 | B | کلکتور عمومی اسنپ‌مارکت | 2 | SIMULATED | fixture بریده‌شده از پاسخ ناشناس واقعی (۲۰۲۶-۱۲-۰۱) + MockTransport | app/connectors/snappmarket_public.py | passed؛ live Not Executed | تست live |
| B5 | B | API رسمی پلتفرم‌ها (با اعتبارنامه) | 1 | BLOCKED | قرارداد مستند API در دسترس نیست؛ با اعتبارنامه هم وضعیت UNSUPPORTED برمی‌گردد (حدس نمی‌زند) | test_credentials_without_documented_contract… | passed (رفتار fail-closed) | نیاز به مستند و اعتبارنامه‌ی پلتفرم |
| B6 | B | جمع‌آوری جایگاه رسانه‌ای (اسلایدر/کاروسل/بنر) مشاهده‌شده | 2 | NOT_IMPLEMENTED | نه parser، نه جدول، نه dataset واردسازی (HTTP 422)؛ S2 | — | S2: NOT_IMPLEMENTED | طراحی جدول + کلکتور/ورود دستی |
| B7 | B | رتبه‌ی کلیدواژه/نتایج جست‌وجو (ذخیره و پایش) | 2 | PARTIAL | قابلیت SEARCH_RESULTS در کلکتورها هست ولی به dataset نگاشت نشده (پیام «no dataset mapping»)؛ ذخیره/تاریخچه‌ی رتبه ندارد | app/ingestion/runner.py:CAPABILITY_DATASET | S3: NOT_IMPLEMENTED برای رتبه‌ی دوزمانه | جدول رتبه + نگاشت |
| B8 | B | جمع‌آوری Cross-sell / کمپین / فروش از پلتفرم | 1 | NOT_IMPLEMENTED | فقط enum قابلیت؛ parser ثبت نشده | app/connectors/base.py | — | — |
| B9 | B | ادب جمع‌آوری: robots.txt، نرخ، بدون دور زدن احراز هویت | 1 | VERIFIED | robots disallow ⇒ بدون درخواست؛ 429 ⇒ retry+گزارش؛ 403 ⇒ AUTH_REQUIRED | app/connectors/http.py | test_v2_connectors passed | — |
| C1 | C | ورود گزارش داخلی CSV/XLSX/JSON با اعلام منشأ (IMPORTED/SIMULATED) | 2 | VERIFIED | S1/S5/S7 از مسیر HTTP؛ نوع/حجم فایل کنترل می‌شود (415/413) | app/ingestion/readers.py; api_v2.py:/ingestion/import | test_v2_api passed | — |
| C2 | C | جمع‌آوری با اسکرین‌شات/OCR | 1 | NOT_IMPLEMENTED | هیچ کدی برای آن نیست | — | — | — |
| D1 | D | اعتبارسنجی، قرنطینه و حذف تکرار | 2 | VERIFIED | S7: ۹ ردیف ⇒ ۳ معتبر، ۶ ردشده با کدهای range/missing/inconsistent/future/duplicate | app/ingestion/datasets.py | S7 PASS + test_v2_ingestion 8 | — |
| D2 | D | نگهداری رکورد خام، هش فایل و ردپای اجرا | 1 | VERIFIED | جدول‌های raw_records/ingestion_runs؛ content_sha256 | app/ingestion/runner.py | test_v2_ingestion passed | — |
| D3 | D | برچسب تازگی (STALE) بدون حذف داده | 1 | VERIFIED | S7: مشاهده‌ی ۲۰ روزه STALE | app/intelligence/promotions.py:freshness | S7 PASS | — |
| D4 | D | گزارش کیفیت داده‌ی تجمیعی (امتیاز/خلاصه) | 1 | PARTIAL | شمارش هر اجرا و فهرست قرنطینه هست؛ گزارش تجمیعی نیست | api_v2.py:/data-quality/* | S7 PARTIAL | endpoint خلاصه‌ی کیفیت |
| E1 | E | تطبیق کالا: نامزد قاعده‌محور با تأیید انسانی | 2 | PARTIAL | درست کار می‌کند (S4) ولی فقط روی workbook نسخه‌ی ۱؛ بارکد فقط یادداشت است، تطبیق برابری بارکد ندارد | core/matching.py | S4: ۴ PASS | اتصال به V2 + قانون GTIN |
| E2 | E | وضعیت‌های MATCHED/CANDIDATE/AMBIGUOUS/MISMATCH/UNMATCHED | 1 | PARTIAL | فقط «هم‌خوان-نامزد»، «مبهم»، «مغایر»؛ UNMATCHED و MATCHED قطعی نیست | core/matching.py:18-20 | S4 | افزودن وضعیت‌ها |
| E3 | E | تطبیق بین‌پلتفرمی در خط لوله‌ی V2 | 2 | NOT_IMPLEMENTED | product_id در V2 از فایل ورودی می‌آید | app/ingestion/datasets.py | S4 NOT_IMPLEMENTED | — |
| F1 | F | تشخیص پروموشن، تاریخچه، رعایت سقف تخفیف | 3 | VERIFIED | S1: تخفیف ۳۰٪ شناسایی، BREACH نسبت به سقف ۲۰٪، رویدادها ثبت | app/intelligence/promotions.py | S1 PASS + test_v2_ingestion/api | — |
| F2 | F | برنامه‌ریزی جایگاه رسانه و کلیدواژه از rate card (فرض، نه مشاهده) | 2 | SIMULATED | knapsack دقیق؛ همه‌ی اعداد از فرض‌های rate card نمونه‌اند | app/media/model.py | test_v2_media 11 passed; S3 PASS | rate card واقعی |
| F3 | F | هوش Cross-sell | 1 | NOT_IMPLEMENTED | — | — | — | — |
| G1 | G | KPIهای رسانه‌ای CTR/CPC/CPM/ROAS/CPA با مدیریت داده‌ی ناقص | 2 | VERIFIED | فرمول در کد و docstring؛ مقدار None در صورت نبود مخرج/ورودی؛ پوشش و روش انتساب گزارش می‌شود | app/analytics/kpi.py | test_v2_kpi_and_optimizer 15 passed | — |
| G2 | G | KPIهای کسب‌وکاری فراتر از رسانه (AOV، CAC، LTV، نرخ تبدیل، سهم بازار …) | 2 | NOT_IMPLEMENTED | جست‌وجوی کد: هیچ‌کدام وجود ندارد (فقط CTR/CPC/CPM/ROAS/CPA و درصد تخفیف) | grep app core | — | تعریف فرمول/منبع داده |
| G3 | G | KPIهای عملکرد عامل | 1 | PARTIAL | فقط elapsed_ms و llm_tokens در خلاصه‌ی اجرا؛ نرخ تأیید/رد و دقت ثبت نمی‌شود | app/agents/agents.py:orchestrate | S1 | KPI تأیید/رد از جدول recommendations |
| H1 | H | Orchestrator | 2 | PARTIAL | فقط PromotionAgent را اجرا می‌کند؛ بقیه «skipped» | app/agents/agents.py:204 | test_full_flow | — |
| H2 | H | PromotionAgent با ابزار محدود (allow-list) | 2 | VERIFIED | ToolBox فقط ابزارهای مجاز؛ بدون تکرار پیشنهاد | app/agents/agents.py:59 | S1/S8 PASS | — |
| H3 | H | BudgetAgent و MediaPlanAgent (قاعده‌محور، با تأیید) | 2 | VERIFIED | پیشنهاد PENDING با شواهد؛ نتیجه‌ی بهینه‌ساز را بازگو می‌کند | agents.py:132,168 | S5 PASS؛ test_v2_media agent | — |
| H4 | H | عامل‌های Media Intelligence / Search Intelligence / Product Matching / Performance Analytics | 2 | NOT_IMPLEMENTED | در V2 وجود ندارند | — | — | — |
| H5 | H | مدل زبانی در عامل‌های V2 | 1 | NOT_IMPLEMENTED | app/ هیچ ارجاعی به LLM ندارد (llm_tokens=0). لایه‌ی LLM فقط برای عامل نسخه‌ی ۱ در core/ است | core/llm*.py | 10 test با ترانسپورت جعلی؛ مدل واقعی هرگز اجرا نشد (Blocked: اعتبار/شبکه) | اجرای واقعی و ارزیابی |
| I1 | I | بهینه‌ساز بودجه‌ی مقید (SciPy brentq، تساوی بازده نهایی) | 3 | VERIFIED | S5: جمع تخصیص = بودجه، سقف خط رعایت، ترتیب مطابق بازده نهایی | app/optimization/budget.py | S5 PASS + 15 test | — |
| I2 | I | ناممکن بودن/موجودی/حداقل-حداکثر صریح | 1 | VERIFIED | INFEASIBLE با دلیل؛ NOT_EXECUTABLE برای نبود موجودی | budget.py | S5 PASS | — |
| I3 | I | مدل پاسخ برآوردشده از داده (نه فرض) | 1 | PARTIAL | تابع توانی با β=۰٫۶ فرضی؛ اطمینان ۰٫۵؛ بدون برازش | budget.py assumptions | S5 | برازش با داده‌ی واقعی |
| I4 | I | اعداد بودجه را مدل زبانی نمی‌سازد | 1 | VERIFIED | بهینه‌ساز و V2 بدون LLM؛ در نسخه‌ی ۱ نگهبان عدد/تصمیم | budget.py; core/llm_agent.py:guard | test_llm_agent passed | — |
| J1 | J | گردش تأیید انسانی (تأیید/ویرایش/رد، 409 برای تصمیم دوباره) | 3 | VERIFIED | S8 PASS؛ عامل فقط PENDING می‌سازد؛ actor با پیشوند agent: رد می‌شود | app/agents/recommendations.py | S8 PASS | — |
| J2 | J | گزارش حسابرسی با پنهان‌سازی اطلاعات حساس | 2 | VERIFIED | هر تصمیم/اجرا با actor ثبت؛ _redact | app/governance.py | S8 PASS | — |
| J3 | J | هیچ اقدام بیرونی (قیمت/بودجه واقعی) انجام نمی‌شود | 1 | VERIFIED | کانکتور نوشتنی نیست؛ audit: executed_externally=False | recommendations.py:111 | S8 | — |
| K1 | K | موجودیت‌های پایگاه‌داده طبق فهرست ممیزی | 2 | PARTIAL | ۱۱ جدول (observations, promotions, events, policies, media_performance, runs, raw, quarantine, recommendations, budget runs, audit)؛ بدون جدول جایگاه رسانه، رتبه کلیدواژه، تطبیق کالا، کاتالوگ | migrations/0001 | — | جداول جدید + مهاجرت |
| L1 | L | API: احراز هویت اجباری، اعتبارسنجی ورودی، صفحه‌بندی | 2 | VERIFIED | ۴۰۱ برای ناشناس؛ Literal/Pydantic؛ صفحه‌بندی | app/api_v2.py | test_v2_api 5 | — |
| M1 | M | صفحات فرانت‌اند (۱۹ صفحه‌ی الزامی ممیزی) | 2 | PARTIAL | ۲۱ مسیر در منو، ولی فقط ~۵ صفحه به API نسخه‌ی ۲ وصل‌اند (داشبورد، پروموشن‌ها، تخصیص بودجه، برنامه‌ی رسانه، بازار واقعی)؛ صفحه‌ی جایگاه‌ها/کلیدواژه/تطبیق V2/Cross-sell/کیفیت داده نیست؛ بیلد موفق، تست رابط ندارد | frontend/src/main.jsx; ops/*.jsx | build OK؛ تست JS: Not Executed | صفحات و تست UI |
| M2 | M | برچسب منشأ داده LIVE/IMPORTED/SIMULATED/STALE/UNAVAILABLE/NEEDS_REVIEW | 2 | PARTIAL | بنر SIMULATED و STALE در پروموشن/رسانه/بودجه هست؛ بقیه‌ی برچسب‌ها یکنواخت نیست | Promotions.jsx:141; Media.jsx:85; BudgetOpt.jsx:84 | — | badge یکسان برای همه‌ی صفحات |
| N1 | N | رمزنگاری رمز عبور، قفل brute-force، کوکی HttpOnly/SameSite/Secure(prod) | 1 | VERIFIED | PBKDF2-SHA256 با ۲۰۰هزار دور؛ ۵ شکست ⇒ قفل ۶۰ ثانیه؛ salt ثابت (ضعف) | api/auth.py | test_auth_pipeline 16 | salt تصادفی |
| N2 | N | اعتبارنامه‌ی پیش‌فرض ممنوع در production | 1 | VERIFIED | رمز پیش‌فرض Active@1405 در production با 403 رد می‌شود؛ در dev عمومی و در /auth/config نمایش داده می‌شود | api/auth.py:103 | test_v2_api:111 | — |
| N3 | N | نقش‌ها Admin/Manager/Analyst/Read Only (RBAC) | 2 | NOT_IMPLEMENTED | فقط یک نقش «مدیر ایکامرس»؛ هر کاربر واردشده می‌تواند تأیید کند | api/auth.py:32 | S8 | طراحی نقش‌ها |
| N4 | N | محدودسازی نرخ عمومی API | 1 | NOT_IMPLEMENTED | فقط قفل ورود (حافظه‌ای) | docs/V2_SECURITY.md:18 | — | میان‌افزار/پروکسی |
| N5 | N | عدم وجود راز واقعی در مخزن | 1 | VERIFIED | اسکن الگوهای کلید در کپی مخزن: صفر مورد؛ .env در .gitignore | scan | Executed | — |
| O1 | O | مجموعه‌ی تست خودکار | 2 | VERIFIED | ۲۱۴ passed، ۱ deselected (live)؛ ۰ failed؛ ۰ skipped | pytest -q | 214 Passed / 0 Failed / 0 Skipped / 1 Not Executed (live) | تست PostgreSQL، live، UI |

## ۴. معماری

* **لایه‌ها:** React (build ایستا در `frontend/dist`) ← FastAPI (`api/main.py` + `app/api_v2.py` با پیشوند `/api/v2`) ← SQLAlchemy/Alembic (SQLite پیش‌فرض، PostgreSQL از طریق `DATABASE_URL`).
* **دو نسخه در یک مخزن:** V1 (workbook اکسل، `core/`، پرونده‌ها و عامل قاعده‌محور + لایه‌ی اختیاری LLM) و V2 (`app/`: کانکتورها، ingestion، پروموشن، رسانه، بهینه‌ساز). این دو **به هم وصل نیستند**: پرونده‌ی V1 از رخداد V2 ساخته نمی‌شود، LLM فقط در V1 است و تطبیق کالا فقط در V1.
* **تصمیم‌های خوب که در عمل دیده شد:** وضعیت دسترسی صریح به‌جای داده‌ی حدسی؛ هر ردیف با منشأ (`origin`) ثبت می‌شود؛ مقدار ناموجود هرگز صفر نمی‌شود؛ عامل فقط پیشنهاد `PENDING` می‌سازد.
* **ضعف:** برچسب `LIVE` را «مسیر کانکتور» می‌دهد، نه اثبات شبکه. در S6 اجرایی که با MockTransport انجام شد در پایگاه‌داده `origin=LIVE` خورد. در تولید باید تضمین شود کلاینت واقعی است یا برچسب از شواهد شبکه گرفته شود.

## ۵. داده و کانکتور

| پلتفرم | قابلیت‌های ثبت‌شده | وضعیت اجرا |
|---|---|---|
| دیجی‌کالا | ۵ قابلیت (قیمت، پروموشن، محصول، جست‌وجو، …) | SIMULATED (fixture ساختگی؛ هرگز روی پاسخ واقعی آزموده نشده) |
| اوکالا | ۵ قابلیت | SIMULATED (fixture واقعیِ بریده‌شده)؛ S6: ۶ ردیف معتبر ثبت شد |
| اسنپ‌مارکت | ۴ قابلیت | SIMULATED؛ S6: با HTTP 503 سه بار تلاش (backoff ۲ و ۴ ثانیه) و سپس `TEMPORARILY_UNAVAILABLE`، بدون ردیف داده |
| API رسمی | — | BLOCKED: بدون مستند/اعتبارنامه |

* جمع‌آوری عمومی به‌طور پیش‌فرض خاموش، با robots.txt و فاصله‌ی زمانی مؤدبانه است؛ ورود/کوکی/دور زدن CAPTCHA ندارد (تست‌ها).
* نگاشت `CAPABILITY_DATASET` فقط قیمت/پروموشن/محصول/کمپین را ذخیره می‌کند. **نتایج جست‌وجو، جایگاه رسانه، Cross-sell و فروش ذخیره نمی‌شوند.**
* روش‌های جمع‌آوری: ورود فایل (VERIFIED)، کانکتور عمومی (SIMULATED)، API رسمی (BLOCKED)، اسکرین‌شات/OCR (NOT_IMPLEMENTED).
* **وضعیت‌های تطبیق کالا:** «هم‌خوان-نامزد»، «مبهم»، «مغایر» در V1 اجرا شد؛ MATCHED قطعی بر پایه‌ی بارکد/GTIN و UNMATCHED وجود ندارد.

## ۶. عامل‌ها

| عامل (طبق فهرست ممیزی) | وضعیت | ابزار/قاعده |
|---|---|---|
| Orchestrator | PARTIAL | فقط `promotion` را اجرا می‌کند، بقیه skipped |
| Promotion | VERIFIED | قاعده‌محور با ToolBox و allow-list (`list_active_promotions`, `read_policy_cap`) |
| Budget | VERIFIED | قاعده‌محور، خروجی بهینه‌ساز را به پیشنهاد تبدیل می‌کند |
| Media (برنامه‌ی جایگاه/کلیدواژه) | VERIFIED روی فرض‌های rate card | قاعده‌محور |
| Media Intelligence (مشاهده‌ی بازار) | NOT_IMPLEMENTED | — |
| Search Intelligence | NOT_IMPLEMENTED | — |
| Product Matching (V2) | NOT_IMPLEMENTED | قاعده‌ی V1 هست ولی عامل V2 نیست |
| Performance Analytics | NOT_IMPLEMENTED | KPI تابعی است نه عامل |

عامل‌های V2 **ابزار-محور اما قاعده‌محور** هستند (`llm_tokens=0`)؛ «agentic با LLM» فقط در V1 و فقط به‌صورت اختیاری وجود دارد و هرگز با مدل واقعی اجرا نشده (اعتبار API/پایداری سرویس). پس ادعای «عامل هوشمند مبتنی بر LLM» برای V2 **پشتیبانی نمی‌شود**.

## ۷. بهینه‌ساز بودجه

* **الگوریتم:** بیشینه‌سازی سود مشارکتی مورد انتظار با ضریب لاگرانژ λ؛ ریشه‌یابی `scipy.optimize.brentq`؛ پاسخ توانی با β فرضی ۰٫۶؛ سقف `max_scale=1.5` نسبت به میانگین تاریخی. (LP/OR-Tools استفاده نشده؛ مسئله‌ی مقعر یک‌بعدی است و این روش برای آن منطقی است.)
* **اجرا (S5، داده‌ی ساختگی ۸۴ ردیف، بودجه ۹٬۰۰۰٬۰۰۰):** وضعیت OPTIMAL؛ جمع تخصیص = ۹٬۰۰۰٬۰۰۰؛ دیجی‌کالا و اسنپ‌مارکت در سقف ۴٫۲م، اوکالا ۶۰۰هزار (بازده نهایی ۶٫۶ در برابر ۲۰٫۴ و ۱۶٫۸)؛ سه سناریو؛ نبود موجودی ⇒ `NOT_EXECUTABLE`؛ حداقل بیش از بودجه ⇒ `INFEASIBLE` با دلیل.
* **عدد ساخته‌شده توسط LLM:** خیر؛ در مسیر V2 اصلاً LLM نیست.
* **محدودیت:** ROAS مورد انتظار ۳۴× از داده‌ی ساختگیِ ۴۰× می‌آید. شکل منحنی و β برازش نشده‌اند و اطمینان ۰٫۵ گزارش می‌شود؛ بنابراین خروجی برای تصمیم واقعی قابل‌اتکا نیست. «مقایسه با تخصیص فعلی» به‌عنوان ورودی وجود ندارد.

## ۸. بک‌اند و فرانت‌اند

* **API:** ~۳۰ مسیر `/api/v2` (کانکتورها، ingestion، data-quality، promotions، recommendations، media، budgets، analytics، audit، sample، market). همه پشت `AuthGate`؛ ناشناس ⇒ ۴۰۱. اعتبارسنجی ورودی با Pydantic/Literal.
* **فرانت‌اند:** ۲۱ مسیر در منو (۱۲ اصلی + ۴ گزارش + ۵ انتقال یادگیری) — کمتر از ۱۹ صفحه‌ی **اختصاصی V2** که ممیزی می‌خواهد؛ فقط حدود پنج صفحه به API V2 متصل‌اند. صفحه‌ی جایگاه رسانه‌ای مشاهده‌شده، رتبه‌ی کلیدواژه، Cross-sell، تطبیق V2 و گزارش کیفیت داده وجود ندارد. برچسب‌گذاری منشأ (SIMULATED/STALE) در سه صفحه هست ولی یکنواخت نیست. بیلد موفق؛ تست خودکار UI نداریم.

## ۹. پایگاه‌داده

جدول‌های مهاجرت `0001`: `audit_events, budget_optimization_runs, discount_policies, ingestion_runs, media_performance_daily, product_observations, promotion_events, promotions, quarantined_records, raw_records, recommendations` (به‌علاوه‌ی `alembic_version`). کلیدهای خارجی و ایندکس طبیعی (`uq_observation_natural`) وجود دارد. **نبود:** کاتالوگ محصول، نگاشت تطبیق، جایگاه رسانه، رتبه‌ی کلیدواژه، Cross-sell، کاربر/نقش.

## ۱۰. امنیت

| مورد | وضعیت |
|---|---|
| هش رمز | PBKDF2-SHA256، ۲۰۰هزار دور، **salt ثابت** (ضعف متوسط) |
| قفل ورود | ۵ شکست/۶۰ ثانیه، در حافظه (با ری‌استارت پاک می‌شود) |
| کوکی | HttpOnly، SameSite=Lax، Secure در production |
| رمز پیش‌فرض | `Active@1405` عمومی است؛ در production رد می‌شود (تست دارد)، در dev روی صفحه‌ی ورود پیشنهاد می‌شود |
| RBAC | **ندارد** — هر نشست = مدیر؛ Admin/Manager/Analyst/Read Only پیاده نشده |
| Rate limit عمومی | ندارد |
| آپلود | فقط csv/xlsx/json و سقف حجم (۴۱۵/۴۱۳ تست‌شده) |
| CORS | فقط `http://localhost:5173` |
| CSRF | بدون توکن؛ تکیه بر SameSite=Lax |
| رازها | در مخزن چیزی یافت نشد؛ `.env` در gitignore |

## ۱۱. نتایج تست

* `pytest -q` (پیش‌فرض، بدون live): **214 Passed · 0 Failed · 0 Skipped · 1 Deselected/Not Executed** در ۹۸٫۶ ثانیه.
* تست live (`@pytest.mark.live`، شبکه‌ی واقعی): Not Executed (Blocked by External Access).
* روی PostgreSQL، Docker و UI: Not Executed.
* بیلد فرانت‌اند: موفق.
* توزیع تعریف‌های تست (تعداد `def test_` به تفکیک فایل؛ مجموع ۲۱۴ به دلیل پارامتری‌شدن بیشتر از ۱۷۴ تعریف است): day1 25، operations 20، auth_pipeline 16، okala_snappmarket 16، kpi_and_optimizer 15، digikala 12، connectors 11، media 11، llm_agent 10، day2 9، ingestion 8، api_and_notebook 6، sample_and_pages 6، v2_api 5، market_snapshot 4.
* هشدار: تعداد زیاد تست نشانه‌ی پوشش کامل نیست؛ بیشترِ تست‌های کلکتور با داده‌ی بازپخش‌شده‌اند.

## ۱۲. نتایج E2E (۸ سناریو؛ همه روی کپی و داده‌ی SIMULATED)

| سناریو | بررسی | نتیجه | جزئیات |
|---|---|---|---|
| S1 تشخیص پروموشن | policy import | PASS | {"run_id":"ING-ce60d59167","status":"ok","dataset":"discount_policies","origin": |
| S1 تشخیص پروموشن | baseline observation imports | PASS | {"run_id":"ING-b3c6d356db","status":"ok","dataset":"product_observations","origin":"SIMULATED","fetc |
| S1 تشخیص پروموشن | no promotion before the discount | PASS | total=0 |
| S1 تشخیص پروموشن | discount detected, percent computed | PASS | discount_pct=0.3 |
| S1 تشخیص پروموشن | cap breach flagged | PASS | compliance=BREACH |
| S1 تشخیص پروموشن | history/events recorded | PASS | {"promotion": {"promotion_id": 1, "platform": "digikala", "platform_product_id": "dkp-A1", "product_id": "PRD-1", "status": "ACTIVE", "original_price": 100000.0 |
| S1 تشخیص پروموشن | agent produced PENDING recommendation with evidence | PASS | n=1 llm_tokens=0 |
| S1 تشخیص پروموشن | V2 breach also opens a V1 case | NOT_IMPLEMENTED | V1 case store is fed by core/monitor.py from the workbook, not by V2 promotions |
| S2 جایگاه رسانه | import dataset for observed banner placements | NOT_IMPLEMENTED | HTTP 422 |
| S2 جایگاه رسانه | connector media_placements capability | BLOCKED | NOT_CONFIGURED: no API credentials (DIGIKALA_API_BASE_URL / _API_TOKEN); optional |
| S2 جایگاه رسانه | table for observed placements / screenshot evidence | NOT_IMPLEMENTED | tables=['alembic_version', 'audit_events', 'budget_optimization_runs', 'discount_policies', 'ingestion_runs', 'media_performance_daily', 'product_observations', 'promotio |
| S2 جایگاه رسانه | placement PLANNING from a rate card (assumptions, not observations) | PASS | keys=['origin', 'currency', 'version', 'note', 'items'] |
| S3 پایش کلیدواژه | keyword planning endpoint (rate-card assumptions) | PASS | HTTP 200 {"origin":"SIMULATED","rate_card_version":"2026-11-30","scenario":"balanced","items":[{"item_id":"DK |
| S3 پایش کلیدواژه | keyword rank observed at two times + change detected | NOT_IMPLEMENTED | no keyword/rank table or endpoint in V2 |
| S3 پایش کلیدواژه | keyword rank history + dashboard | NOT_IMPLEMENTED |  |
| S4 تطبیق کالا | same specs -> candidate needing human confirmation | PASS | هم‌خوان؛ نامزد بدون بارکد (تأیید انسانی) |
| S4 تطبیق کالا | '2 کیلوگرم' wording understood | PASS | هم‌خوان؛ نامزد بدون بارکد (تأیید انسانی) \| [] \| ['بارکد صفحه موجود نیست'] |
| S4 تطبیق کالا | different weight -> MISMATCH | PASS | مغایر؛ ارجاع به انسان |
| S4 تطبیق کالا | missing weight -> AMBIGUOUS | PASS | مبهم؛ ارجاع به انسان |
| S4 تطبیق کالا | exact barcode/GTIN equality -> MATCHED | NOT_IMPLEMENTED | barcode present but weight differs -> مغایر؛ ارجاع به انسان; no barcode-equality rule |
| S4 تطبیق کالا | matching wired into V2 ingestion / cross-platform | NOT_IMPLEMENTED | V2 product_id comes from the uploaded file; core.matching runs only on the V1 workbook |
| S4 تطبیق کالا | statuses UNMATCHED / CANDIDATE named as in spec | PARTIAL | implemented: matched-candidate, ambiguous, mismatch; no UNMATCHED state |
| S5 بهینه‌سازی بودجه | history import (84 rows) | PASS | valid=84 |
| S5 بهینه‌سازی بودجه | allocation does not exceed budget | PASS | allocated=9000000 budget=9000000 status=OPTIMAL totals={'allocated': 9000000.0, 'unallocated': 0.0, 'utilization': 1.0, 'expected_attributed_revenue': 267363380.44116518, |
| S5 بهینه‌سازی بودجه | three scenarios produced | PASS | {'conservative': 'OPTIMAL', 'balanced': 'OPTIMAL', 'aggressive': 'OPTIMAL'} |
| S5 بهینه‌سازی بودجه | per-line max cap respected | PASS | [('digikala', 4200000, 4200000.0), ('okala', 600000, 4200000.0), ('snappmarket', 4200000, 4200000.0)] |
| S5 بهینه‌سازی بودجه | ordering follows marginal ROAS (digikala > okala) | PASS | [('digikala', 20.41, 4200000), ('okala', 6.67, 600000), ('snappmarket', 16.84, 4200000)] |
| S5 بهینه‌سازی بودجه | out-of-stock line gets 0 + reason | PASS | status=NOT_EXECUTABLE reasons=['inventory unavailable'] |
| S5 بهینه‌سازی بودجه | infeasible constraints reported, not silently broken | PASS | status=INFEASIBLE reasons=['digikala: minimum 6,000,000 exceeds maximum 4,200,000', 'minimum and committed spend 6,000,000 exceed the total budget 5,000,000'] |
| S5 بهینه‌سازی بودجه | pending recommendation requires approval | PASS | ['REC-6716718b10'] |
| S5 بهینه‌سازی بودجه | explanation text from rules (no LLM numbers) | PASS | ['The budget is binding: every optimised line is funded until its marginal contribution per toman equals 1.667 (the same for all lines).', ' |
| S5 بهینه‌سازی بودجه | expected ROAS consistent with history (diminishing returns) | PASS | digikala expected_roas=34.0x vs historical 40.0x (40x) — extrapolated from SIMULATED history; confidence=0.5 |
| S5 بهینه‌سازی بودجه | explicit current-vs-proposed allocation delta | PARTIAL | history by platform exists; no 'current plan' input so no delta field |
| S6 خطای کانکتور | failure recorded with explicit status | PASS | {'status': 'unavailable', 'access_status': 'TEMPORARILY_UNAVAILABLE', 'reason': 'gave up after 3 attempts (HTTP 503)'} |
| S6 خطای کانکتور | retries with backoff before giving up | PASS | page requests=3 backoff sleeps=[2.0, 4.0] |
| S6 خطای کانکتور | other platform still ingests | PASS | okala valid=6 status=ok |
| S6 خطای کانکتور | both runs in ingestion history with origin LIVE | PASS | [{'platform': 'snappmarket', 'status': 'unavailable', 'access_status': 'TEMPORARILY_UNAVAILABLE', 'retry_count': 0, 'origin': 'LIVE'}, {'platform': 'okala', 'status': 'ok |
| S6 خطای کانکتور | failed run produced no data rows | NOTE | S6 fixture is a recorded real response replayed via MockTransport => origin label LIVE is NOT evidence of live network access |
| S7 کیفیت داده | valid / rejected / duplicate counts | PASS | 9 rows = 3 valid (q-1,q-2,q-7) + 6 rejected (1 in-file duplicate, 4 invalid price, 1 future date): {'valid': 3, 'rejected': 6, 'duplicates': 0, 'fetched': 9} |
| S7 کیفیت داده | distinct issue codes recorded | PASS | [('*', 'duplicate'), ('observed_at', 'future'), ('sale_price', 'inconsistent'), ('sale_price', 'missing'), ('sale_price', 'range')] |
| S7 کیفیت داده | old offer labelled STALE | PASS | STALE |
| S7 کیفیت داده | missing list price is not a 0% discount | PASS | absent |
| S7 کیفیت داده | rejected rows never reach promotions | PASS | ['dkp-A1', 'okala-194645@4957', 'okala-194645@55247', 'okala-194649@4957', 'okala-194649@55247', 'q-1', 'q-7'] |
| S7 کیفیت داده | aggregated data-quality report/score | PARTIAL | per-run counts + quarantine listing only |
| S8 تأیید انسانی | reject with note | PASS | {"recommendation_id":"REC-3d3b82b3bb","agent":"promotion","entity_type":"offer","entity_id":"digikal |
| S8 تأیید انسانی | decided item cannot be decided again (409) | PASS |  |
| S8 تأیید انسانی | approve with edited action | PASS | {"recommendation_id":"REC-c3be5a38b2","agent":"budget","entity_type":"budget_run","entity_id":"OPT-39b6f8512e","finding":"سناریوی «متعادل»:  |
| S8 تأیید انسانی | decisions audited with actor | PASS | ['agents.run', 'budget.optimize', 'ingestion.run', 'ingestion.unavailable', 'recommendation.created', 'recommendation.edited', 'recommendation.rejected'] |
| S8 تأیید انسانی | anonymous cannot decide | PASS |  |
| S8 تأیید انسانی | role separation Admin/Manager/Analyst/ReadOnly | NOT_IMPLEMENTED | single role (manager); any logged-in user can approve |

**جمع‌بندی سناریوها:** S1، S5، S6 (روی بازپخش)، S7، S8 با موفقیت اجرا شدند. S2 و S3 فقط در حد «برنامه‌ریزی با فرض rate card» کار می‌کنند و **پایش مشاهده‌ای** ندارند. S4 در V1 کار می‌کند و در V2 وصل نیست. هیچ مورد FAIL باقی نماند. (یک بررسی «NOTE» در S6 فقط یادآوری است که برچسب LIVE در آن اجرا ناشی از بازپخش بود و نباید PASS محسوب شود.)

## ۱۳. مشکلات بحرانی

1. **شکاف نیازمندی‌های اصلی:** پایش جایگاه‌های رسانه‌ای، رتبه‌ی کلیدواژه و Cross-sell (B6، B7، B8، F3) پیاده نشده‌اند؛ هر ادعای «پوشش کامل» نادرست است.
2. **هیچ شواهدی از داده‌ی واقعی:** همه‌ی اعداد بودجه و ROAS از داده‌ی ساختگی‌اند؛ کلکتورها فقط با بازپخش آزموده شده‌اند.
3. **برچسب LIVE قابل‌اعتماد نیست** (S6): مسیر کانکتور خودش LIVE می‌زند، حتی اگر ترانسپورت جعلی باشد.
4. **نبود RBAC:** هر کاربر واردشده می‌تواند پیشنهاد را تأیید کند.
5. **بهینه‌ساز بدون مدل پاسخ برازش‌شده:** β=۰٫۶ فرضی؛ خروجی فقط برای نمایش مناسب است.
6. **تطبیق کالا و LLM جدا از V2** هستند؛ داستان «عامل هوشمند روی V2» کامل نیست و LLM با مدل واقعی هرگز راستی‌آزمایی نشد.

## ۱۴. قابلیت‌های ناموجود (NOT_IMPLEMENTED)

جمع‌آوری جایگاه رسانه‌ای مشاهده‌شده · رتبه/تاریخچه‌ی کلیدواژه · Cross-sell · اسکرین‌شات/OCR · تطبیق کالا در V2 · KPIهای کسب‌وکاری (AOV، CAC، LTV، تبدیل، سهم بازار …) · عامل‌های Media/Search Intelligence، Product Matching و Performance Analytics در V2 · LLM در V2 · RBAC · rate limit عمومی · زمان‌بندی جمع‌آوری V2 · گزارش تجمیعی کیفیت داده.

## ۱۵. اصلاحات پیشنهادی

| اولویت | اقدام | چرا |
|---|---|---|
| **P0** | یا پیاده‌سازی جایگاه رسانه/رتبه‌ی کلیدواژه (جدول + ورود دستی/کلکتور + صفحه) یا حذف صریح این ادعا از README/ارائه | جلوگیری از ادعای غلط در داوری |
| **P0** | در ارائه همه‌ی اعداد بودجه/ROAS را «شبیه‌سازی‌شده» اعلام کنید | صداقت داده |
| **P1** | اتصال تطبیق کالا به ingestion V2 + قانون برابری GTIN + وضعیت‌های UNMATCHED/MATCHED | نیازمندی E |
| **P1** | تعیین `origin` از شواهد شبکه (نه صرفاً مسیر کانکتور) | قابل‌اعتماد شدن LIVE |
| **P1** | نقش‌ها (حداقل Manager/Analyst/Read Only) و محدودکردن تأیید | امنیت |
| **P1** | اجرای تست live کنترل‌شده روی هر سه پلتفرم از شبکه‌ی کاربر | تبدیل SIMULATED به VERIFIED |
| **P2** | برازش منحنی پاسخ بودجه با داده‌ی واقعی و گزارش بازه‌ی عدم‌قطعیت | بهینه‌ساز |
| **P2** | اجرای تست روی PostgreSQL، build Docker، تست UI | A2، A3، M1 |
| **P2** | زمان‌بندی collect_all و KPIهای کسب‌وکاری | G2، A4 |
| **P2** | اجرای واقعی مدل زبانی و ثبت نتیجه | H5 |
| **P3** | salt تصادفی برای هر کاربر، rate limit عمومی، گزارش کیفیت داده، برچسب یکنواخت منشأ | سخت‌سازی |

## ۱۶. آمادگی تولید

| سطح | آیا؟ | دلیل |
|---|---|---|
| Demo Only | **بله** | سناریوی نمایشی و داده‌ی ساختگی با برچسب روشن |
| Internal Testing | **بله، با احتیاط** | با ورود فایل‌های داخلی واقعی و تأیید دستی؛ نبود RBAC و تست PostgreSQL |
| Pilot | **خیر** | بدون اجرای زنده، بدون پایش رسانه/کلیدواژه، بدون نقش‌ها |
| Production | **خیر** | — |

## ۱۷. حکم نهایی

سامانه در محدوده‌ی «پروموشن + بهینه‌سازی بودجه + تأیید انسانی + حسابرسی» **با شواهد اجرایی ۲۱۴ تست و ۸ سناریو** درست کار می‌کند و صادقانه رفتار می‌کند (به‌جای حدس، وضعیت «در دسترس نیست» می‌دهد). اما پوشش کامل شرح پروژه **70٪ پیاده‌سازی** و فقط **57٪ راستی‌آزمایی‌شده** است؛ بخش پایش رسانه/کلیدواژه/Cross-sell و عامل‌های مرتبط وجود ندارد و هیچ داده‌ی زنده‌ای دیده نشده. برای ارائه، آن را «نمونه‌ی نمایشی با خط لوله‌ی واقعی و داده‌ی شبیه‌سازی‌شده» معرفی کنید، نه «سامانه‌ی عملیاتی».
