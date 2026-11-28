import re, os
p = "ui/forecast.html"
if not os.path.exists(p):
    raise SystemExit("ui/forecast.html not found. Run blocks 4c and 4d first.")
s = open(p, encoding="utf-8").read()
reps = [
 ("H=36,", "H=0,"),
 ("history and 2020 forecast", "next 12 months"),
 ("○ Actual 2020 (where available)", "○ Same month in 2019 (last year in the dataset)"),
 ("● History (monthly mean)", "Fitted on 2017-2019 monthly means"),
 ("Trend + seasonality regression (ours)", "Seasonal regression, no trend (ours)"),
 ("projects 2020. Months from 2020 that exist in the dataset are drawn as hollow dots, so the forecast can be compared with what actually happened.",
  "projects the next 12 months (Dec 2026 to Nov 2027). Hollow dots show the same calendar month in 2019, the last full year in the dataset, for reference."),
 ("with a linear trend and yearly seasonal terms (two harmonics)",
  "with yearly seasonal terms (two harmonics) and no trend"),
]
for a, b in reps:
    if a not in s:
        print("WARNING: not found:", a[:45])
    s = s.replace(a, b)
note = ('<div class="note">This is a seasonal projection, not a prediction of actual future readings. '
        'The model learned the yearly pattern from 2017-2019 and the dataset ends in mid-2020, so values from '
        'Dec 2026 onward assume that pattern still holds. It cannot know about changes since then, such as weather, '
        'policy, new pollution sources or the COVID-19 period. The accuracy table shows how well the same method '
        'predicted 2019 from earlier years (one year ahead), which does not measure accuracy six years ahead. '
        'Treat the output as the typical seasonal expectation, and refit on current data (for example from CPCB or '
        'OpenAQ) before relying on it. The shaded band is an approximate 95% range from past errors, not a guarantee.</div>')
s = re.sub(r'<div class="note">.*?</div>', lambda m: note, s, count=1, flags=re.S)
open(p, "w", encoding="utf-8").write(s)
print("patched")
