import html
from flask import Flask, jsonify
from src.models.aggregratedmeasurement import AggregatedMeasurement

app = Flask(__name__)
INF = float("inf")

# CPCB National AQI breakpoints (indicative: official values use 24-hour averages)
LEVELS = {
    "PM2.5": [(30, "Good"), (60, "Satisfactory"), (90, "Moderate"),
              (120, "Poor"), (250, "Very Poor"), (INF, "Severe")],
    "PM10": [(50, "Good"), (100, "Satisfactory"), (250, "Moderate"),
             (350, "Poor"), (430, "Very Poor"), (INF, "Severe")],
}
COLORS = {"Good": "#00a651", "Satisfactory": "#8dc63f", "Moderate": "#f7d117",
          "Poor": "#f7941d", "Very Poor": "#ed1c24", "Severe": "#8b0000", "N/A": "#999999"}
WHITE_TEXT = {"Good", "Very Poor", "Severe", "N/A"}

STYLE = """
body{font-family:Arial,sans-serif;margin:24px;background:#f4f6f8;color:#222}
h1{margin-bottom:4px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:16px}
.card{background:#fff;border-radius:10px;padding:14px 18px;box-shadow:0 1px 4px rgba(0,0,0,.15)}
.row{display:flex;align-items:center;gap:8px;margin:10px 0}
.lbl{width:50px;font-weight:bold}
.track{flex:1;background:#e5e5e5;border-radius:6px;height:14px}
.bar{height:14px;border-radius:6px}
.val{width:110px;font-size:13px}
.badge{font-size:12px;padding:2px 8px;border-radius:10px;white-space:nowrap}
.note{font-size:12px;color:#555;margin-top:20px}
"""


def category(param, value):
    for limit, label in LEVELS.get(param, []):
        if value <= limit:
            return label
    return "N/A"


def load_rows():
    rows = []
    for a in AggregatedMeasurement.get_all_aggregations():
        rows.append({
            "city": a.city,
            "country": a.country,
            "param": a.param,
            "unit": a.unit,
            "value": round(a.aggregated_value, 1),
            "measurements": a.number_of_measurements_in_window,
            "window_hours": a.aggregation_window_hours,
            "last_updated_local": a.lastest_measurement_time_local,
            "category": category(a.param, a.aggregated_value),
        })
    rows.sort(key=lambda r: (r["city"], r["param"]))
    return rows


@app.route("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/api/aggregations")
def all_aggregations():
    return jsonify(load_rows())


@app.route("/api/city/<name>")
def city_data(name):
    rows = [r for r in load_rows() if r["city"].lower() == name.lower()]
    if not rows:
        return jsonify({"error": "city not found"}), 404
    return jsonify(rows)


@app.route("/")
def dashboard():
    rows = load_rows()
    cities = {}
    for r in rows:
        cities.setdefault(r["city"], []).append(r)

    pm25 = [r for r in rows if r["param"] == "PM2.5"]
    if pm25:
        worst = max(pm25, key=lambda r: r["value"])
        summary = "Highest PM2.5 right now: <b>%s</b> (%s, %s)" % (
            html.escape(worst["city"]), worst["value"], worst["category"])
    else:
        summary = "No data yet"

    cards = ""
    for city, items in cities.items():
        lines = ""
        for r in items:
            width = min(r["value"] / 450 * 100, 100)
            color = COLORS[r["category"]]
            text = "#fff" if r["category"] in WHITE_TEXT else "#000"
            lines += (
                "<div class='row'><div class='lbl'>%s</div>"
                "<div class='track'><div class='bar' style='width:%.0f%%;background:%s'></div></div>"
                "<div class='val'>%s %s</div>"
                "<span class='badge' style='background:%s;color:%s'>%s</span></div>"
            ) % (html.escape(r["param"]), width, color, r["value"],
                 html.escape(r["unit"]), color, text, r["category"])
        cards += "<div class='card'><h2>%s</h2>%s<small>Updated: %s</small></div>" % (
            html.escape(city), lines, html.escape(items[0]["last_updated_local"]))

    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta http-equiv='refresh' content='10'>"
        "<title>North India Air Quality</title><style>" + STYLE + "</style></head><body>"
        "<h1>Air Quality Monitor - North Indian Cities (Sample Data)</h1>"
        "<p>" + summary + "</p><div class='grid'>" + cards + "</div>"
        "<p class='note'>Pipeline: SQS, Lambda handler, DynamoDB, S3 (local AWS simulator). "
        "Values are illustrative sample data. Categories follow CPCB AQI breakpoints "
        "(indicative, 3-hour average).</p></body></html>"
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)
