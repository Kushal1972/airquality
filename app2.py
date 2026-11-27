import html
from flask import jsonify
from app import app, category, COLORS, WHITE_TEXT

MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]

def load_seasonal():
    data = {}
    with open("seasonal.tsv", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 3:
                continue
            key, avg, n = parts
            city, month = key.split("|")
            data.setdefault(city, {})[int(month)] = float(avg)
    return data

def uplift(months):
    try:
        winter = (months[10] + months[11]) / 2
        base = (months[7] + months[8]) / 2
        return round(winter / base, 2)
    except (KeyError, ZeroDivisionError):
        return None

@app.route("/api/seasonal")
def seasonal_api():
    out = {}
    for city, m in load_seasonal().items():
        out[city] = {"monthly_avg_pm25": {str(k): v for k, v in sorted(m.items())},
                     "oct_nov_vs_jul_aug": uplift(m)}
    return jsonify(out)

@app.route("/seasonal")
def seasonal_page():
    data = load_seasonal()
    ranked = sorted(data.items(), key=lambda kv: (uplift(kv[1]) or 0), reverse=True)
    head = "".join("<th>%s</th>" % m for m in MONTHS)
    rows = ""
    for city, m in ranked:
        cells = ""
        for mo in range(1, 13):
            v = m.get(mo)
            if v is None:
                cells += "<td>-</td>"
                continue
            cat = category("PM2.5", v)
            txt = "#fff" if cat in WHITE_TEXT else "#000"
            cells += "<td style='background:%s;color:%s'>%d</td>" % (COLORS[cat], txt, round(v))
        u = uplift(m)
        rows += "<tr><td><b>%s</b></td>%s<td>%s</td></tr>" % (
            html.escape(city), cells, ("%sx" % u) if u else "-")
    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>Seasonal PM2.5</title>"
        "<style>body{font-family:Arial;margin:24px}table{border-collapse:collapse}"
        "td,th{border:1px solid #bbb;padding:5px 8px;text-align:center;font-size:13px}"
        "th{background:#eee}</style></head><body>"
        "<h1>Monthly average PM2.5 by city (2015-2020)</h1>"
        "<p>Computed with a MapReduce job (mapper, shuffle/sort, reducer) over the Kaggle "
        "'Air Quality Data in India' dataset. Cells are colored by CPCB PM2.5 category "
        "(indicative). Last column: Oct-Nov average divided by Jul-Aug average.</p>"
        "<table><tr><th>City</th>" + head + "<th>Oct-Nov vs Jul-Aug</th></tr>" + rows + "</table>"
        "<p style='font-size:12px;color:#555'>A seasonal rise is consistent with winter "
        "conditions and crop-residue burning, but this data alone does not prove the cause.</p>"
        "</body></html>"
    )

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)
