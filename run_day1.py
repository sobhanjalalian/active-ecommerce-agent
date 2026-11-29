"""Print the Day-1 snapshot at the scenario cutoff. Usage: python run_day1.py [path.xlsx]"""
import sys

from core import ingest, rules

path = sys.argv[1] if len(sys.argv) > 1 else "data/active_sample.xlsx"
wb = ingest.load(path)
c = wb.config
print(f"مقطع تحلیل: روز {c.cutoff_day} ساعت {c.cutoff_hour_of_day:g}  (ساعت پیوسته {c.cutoff_hours:g})")
print(f"آستانه تازگی شاهد: {c.max_observation_age_h:g} ساعت\n")

t = rules.total_realization(wb)
print(f"تحقق تجمعی: {t['sales']:,.0f} / {t['target']:,.0f} = {t['realization']:.2%}")
r = rules.realization(wb)
for _, x in r.iterrows():
    val = f"{x.realization_to_date:.1%}" if x.realization_status == "محاسبه‌شده" else x.realization_status
    print(f"  {x.month:6} {x.account_id:10} {val}")

s = rules.breach_summary(wb)
print("\nتخفیف بالاتر از سقف:")
print(f"  مشاهده‌های دارای عبور از سقف: {s['breach_observations']}")
print(f"  عرضه‌های متمایز: {s['offers_with_any_breach']}")
print(f"  عرضه‌هایی که الان با شاهد تازه عبور کرده‌اند: {s['offers_breaching_now_fresh']}")

m = rules.media_checks(wb)
print("\nوضعیت شواهد تبلیغات:")
for k, v in m["evidence_status"].value_counts().items():
    print(f"  {k}: {v}")

print("\nمغایرت دو سطح موجودی (ناموجود محلی، موجود در اکانت):")
for _, x in rules.stock_level_conflicts(wb).iterrows():
    print(f"  {x.observation_id} {x.offer_id}: موجودی اکانت {x.available_units:.0f}")
