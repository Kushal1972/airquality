import json, math
from collections import defaultdict
import numpy as np

MIN_DAYS = 10
WINDOW = 36              # use the 36 most recent months before the cut
BT_CUT = 48              # backtest: train on 2016-2018, test on 2019 (t=0 is Jan 2015)
FIT_CUT = 60             # final fit: 2017-2019 (2020 excluded because of lockdown)
import sys
_y = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
_m = int(sys.argv[2]) if len(sys.argv) > 2 else 12
START_T = (_y - 2015) * 12 + _m - 1
HORIZON = int(sys.argv[3]) if len(sys.argv) > 3 else 12

def ym(t):
    return "%04d-%02d" % (2015 + t // 12, t % 12 + 1)

def load():
    series = defaultdict(dict)
    with open("monthly.tsv", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 3 or int(parts[2]) < MIN_DAYS:
                continue
            city, s = parts[0].split("|")
            t = (int(s[:4]) - 2015) * 12 + int(s[5:7]) - 1
            series[city][t] = float(parts[1])
    return series

def design(ts, trend):
    rows = []
    for t in ts:
        a = 2 * math.pi * (t % 12) / 12
        row = [1.0, math.sin(a), math.cos(a), math.sin(2 * a), math.cos(2 * a)]
        if trend:
            row.append(t / 12.0)
        rows.append(row)
    return np.array(rows)

def fit(obs, trend):
    ts = sorted(obs)
    X = design(ts, trend)
    y = np.array([obs[t] for t in ts])
    coef = np.linalg.lstsq(X, y, rcond=None)[0]
    resid = y - X @ coef
    sd = float(np.sqrt((resid ** 2).sum() / max(len(ts) - X.shape[1], 1)))
    return coef, sd

def predict(coef, ts, trend):
    return np.maximum(design(ts, trend) @ coef, 0.0)

def mean(x):
    return round(sum(x) / len(x), 2) if x else None

series = load()

# ---- backtest: train 2016-2018, test 2019 ----
m0, m1, nv, av = [], [], [], []
city_mae, city_rmse = {}, {}
for city, obs in series.items():
    train = {t: v for t, v in obs.items() if BT_CUT - WINDOW <= t < BT_CUT}
    test = {t: v for t, v in obs.items() if BT_CUT <= t < BT_CUT + 12}
    if len(train) < 24 or len(test) < 6:
        continue
    c0, _ = fit(train, False)     # seasonal only (the model we use)
    c1, _ = fit(train, True)      # seasonal + trend (comparison)
    e0, e1, en, ea = [], [], [], []
    for t, actual in test.items():
        prev = train.get(t - 12)
        same = [v for tt, v in train.items() if tt % 12 == t % 12]
        if prev is None or not same:
            continue
        e0.append(abs(float(predict(c0, [t], False)[0]) - actual))
        e1.append(abs(float(predict(c1, [t], True)[0]) - actual))
        en.append(abs(prev - actual))
        ea.append(abs(sum(same) / len(same) - actual))
    if len(e0) >= 6:
        city_mae[city] = sum(e0) / len(e0)
        city_rmse[city] = math.sqrt(sum(x * x for x in e0) / len(e0))
        m0.append(city_mae[city]); m1.append(sum(e1) / len(e1))
        nv.append(sum(en) / len(en)); av.append(sum(ea) / len(ea))

# ---- final: fit on 2017-2019, project Dec 2026 - Nov 2027 ----
out = {}
for city, obs in series.items():
    train = {t: v for t, v in obs.items() if FIT_CUT - WINDOW <= t < FIT_CUT}
    if len(train) < 24:
        continue
    coef, sd = fit(train, False)
    fts = list(range(START_T, START_T + HORIZON))
    pred = predict(coef, fts, False)
    band = 1.96 * max(sd, city_rmse.get(city, 0.0))
    forecast = [{"month": ym(t), "value": round(float(p), 1),
                 "low": round(max(float(p) - band, 0.0), 1), "high": round(float(p) + band, 1)}
                for t, p in zip(fts, pred)]
    ref = {}
    for t in fts:
        tt = 48 + (t % 12)                 # same calendar month in 2019
        if tt in obs:
            ref[ym(t)] = round(obs[tt], 1)
    out[city] = {
        "history": {},
        "forecast": forecast,
        "actual": ref,
        "backtest_mae_2019": round(city_mae[city], 1) if city in city_mae else None,
    }

result = {
    "meta": {"forecast_start": ym(START_T), "fitted_on": "2017-2019",
             "model": "seasonal regression, no trend"},
    "evaluation": {"model_mae": mean(m0), "trend_model_mae": mean(m1),
                   "seasonal_naive_mae": mean(nv), "month_avg_mae": mean(av),
                   "n_cities": len(m0), "test_period": "2019 (trained on 2016-2018)"},
    "cities": out,
}
with open("forecast.json", "w", encoding="utf-8") as f:
    json.dump(result, f, indent=1)

e = result["evaluation"]
print("Cities with a projection:", len(out), "| first month:", ym(START_T))
print("Backtest 2019 MAE (lower is better), %d cities:" % e["n_cities"])
print("  seasonal, no trend (used) :", e["model_mae"])
print("  seasonal + trend          :", e["trend_model_mae"])
print("  same month last year      :", e["seasonal_naive_mae"])
print("  month average             :", e["month_avg_mae"])
