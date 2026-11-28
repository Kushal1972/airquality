import json, math
from collections import defaultdict
import numpy as np

MIN_DAYS = 10            # ignore months with fewer daily readings
FIT_END = 60             # fit on months before Jan 2020 (t=0 is Jan 2015)
BT_TRAIN_END = 48        # backtest: train before Jan 2019, test on 2019
HORIZON = 12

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

def design(ts):
    rows = []
    for t in ts:
        a = 2 * math.pi * (t % 12) / 12
        rows.append([1.0, t / 12.0, math.sin(a), math.cos(a), math.sin(2 * a), math.cos(2 * a)])
    return np.array(rows)

def fit(obs):
    ts = sorted(obs)
    X = design(ts)
    y = np.array([obs[t] for t in ts])
    coef = np.linalg.lstsq(X, y, rcond=None)[0]
    resid = y - X @ coef
    sd = float(np.sqrt((resid ** 2).sum() / max(len(ts) - X.shape[1], 1)))
    return coef, sd

def predict(coef, ts):
    return np.maximum(design(ts) @ coef, 0.0)

series = load()

# ---- backtest: train 2015-2018, test 2019 ----
m_all, n_all, a_all, per_city = [], [], [], {}
for city, obs in series.items():
    train = {t: v for t, v in obs.items() if t < BT_TRAIN_END}
    test = {t: v for t, v in obs.items() if BT_TRAIN_END <= t < FIT_END}
    if len(train) < 24 or len(test) < 6:
        continue
    coef, _ = fit(train)
    em, en, ea = [], [], []
    for t, actual in test.items():
        prev = train.get(t - 12)
        same = [v for tt, v in train.items() if tt % 12 == t % 12]
        if prev is None or not same:
            continue
        em.append(abs(float(predict(coef, [t])[0]) - actual))
        en.append(abs(prev - actual))
        ea.append(abs(sum(same) / len(same) - actual))
    if len(em) >= 6:
        per_city[city] = sum(em) / len(em)
        m_all.append(per_city[city]); n_all.append(sum(en) / len(en)); a_all.append(sum(ea) / len(ea))

def mean(x):
    return round(sum(x) / len(x), 2) if x else None

# ---- final: fit on 2015-2019, forecast 2020 ----
out, janfeb = {}, []
for city, obs in series.items():
    train = {t: v for t, v in obs.items() if t < FIT_END}
    if len(train) < 24:
        continue
    coef, sd = fit(train)
    fts = list(range(FIT_END, FIT_END + HORIZON))
    pred = predict(coef, fts)
    band = 1.96 * sd
    forecast = [{"month": ym(t), "value": round(float(p), 1),
                 "low": round(max(float(p) - band, 0.0), 1), "high": round(float(p) + band, 1)}
                for t, p in zip(fts, pred)]
    errs = [abs(float(pred[i]) - obs[t]) for i, t in enumerate(fts[:2]) if t in obs]
    if errs:
        janfeb.append(sum(errs) / len(errs))
    out[city] = {
        "history": {ym(t): round(v, 1) for t, v in train.items() if t >= FIT_END - 36},
        "forecast": forecast,
        "actual": {ym(t): round(obs[t], 1) for t in fts if t in obs},
        "backtest_mae_2019": round(per_city[city], 1) if city in per_city else None,
    }

result = {"evaluation": {"model_mae": mean(m_all), "seasonal_naive_mae": mean(n_all),
                         "month_avg_mae": mean(a_all), "n_cities": len(m_all),
                         "test_period": "2019 (trained on 2015-2018)",
                         "holdout_janfeb_2020_mae": mean(janfeb)},
          "cities": out}
with open("forecast.json", "w", encoding="utf-8") as f:
    json.dump(result, f, indent=1)

e = result["evaluation"]
print("Cities with a forecast:", len(out))
print("Backtest 2019 MAE (lower is better), %d cities:" % e["n_cities"])
print("  our model          :", e["model_mae"])
print("  same month last yr :", e["seasonal_naive_mae"])
print("  month average      :", e["month_avg_mae"])
print("Jan-Feb 2020 holdout MAE:", e["holdout_janfeb_2020_mae"])
