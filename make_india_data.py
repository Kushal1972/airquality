import json, copy, sys
from datetime import datetime, timedelta, timezone

SRC = "mock_data/mock_data.json"
OUT = "mock_data/mock_data_india.json"

with open(SRC, encoding="utf-8") as f:
    original = json.load(f)

# reuse a real PM10 record from the original file so the format is identical
template = None
for rec in original["mock_data"]:
    if rec["MessageAttributes"]["parameter"]["Value"].lower() == "pm10":
        template = rec
        break
if template is None:
    sys.exit("No pm10 record found in mock_data.json")

# ILLUSTRATIVE sample values, not real measurements
CITIES = [
    ("Delhi", 28.6139, 77.2090, 200),
    ("Ludhiana", 30.9010, 75.8573, 150),
    ("Amritsar", 31.6340, 74.8723, 135),
    ("Patiala", 30.3398, 76.3869, 125),
]
PARAMS = [("pm2.5", 1.0), ("pm10", 1.6)]

now = datetime.now(timezone.utc).replace(microsecond=0)
records = []
for city, lat, lon, base in CITIES:
    for hours_back in (0, 1, 2):
        for idx, (param, factor) in enumerate(PARAMS):
            # 1-second offset per parameter: the table key is city + timestamp,
            # so two parameters at the same second would overwrite each other
            ts = now - timedelta(hours=hours_back, seconds=idx)
            local = ts + timedelta(hours=5, minutes=30)
            rec = copy.deepcopy(template)
            a = rec["MessageAttributes"]
            a["country"]["Value"] = "IN"
            a["city"]["Value"] = city
            a["location"]["Value"] = "Sample Station"
            a["sourceName"]["Value"] = "Sample data"
            a["parameter"]["Value"] = param
            a["latitude"]["Value"] = str(lat)
            a["longitude"]["Value"] = str(lon)
            a["value"]["Value"] = str(round(base * factor + hours_back * 3, 1))
            a["date_utc"]["Value"] = ts.strftime("%Y-%m-%dT%H:%M:%S.000Z")
            a["date_local"]["Value"] = local.strftime("%Y-%m-%dT%H:%M:%S+05:30")
            records.append(rec)

with open(OUT, "w", encoding="utf-8") as f:
    json.dump({"mock_data": records}, f, ensure_ascii=False, indent=2)
print(f"Wrote {len(records)} records to {OUT}")
