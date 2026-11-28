import os
from flask import Flask, jsonify, Response
from app import load_rows
from app2 import load_seasonal, uplift

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
app = Flask(__name__)


def read_ui(name):
    with open(os.path.join(UI, name), encoding="utf-8") as f:
        return f.read()


@app.route("/")
def live_page():
    return Response(read_ui("live.html"), mimetype="text/html")


@app.route("/seasonal")
def seasonal_page():
    return Response(read_ui("seasonal.html"), mimetype="text/html")


@app.route("/ui/style.css")
def stylesheet():
    return Response(read_ui("style.css"), mimetype="text/css")


@app.route("/favicon.ico")
def favicon():
    return ("", 204)


@app.route("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/api/aggregations")
def aggregations():
    try:
        return jsonify(load_rows())
    except Exception as e:
        return jsonify({"error": "data store unavailable", "detail": str(e)}), 503


@app.route("/api/city/<name>")
def city_data(name):
    try:
        rows = [r for r in load_rows() if r["city"].lower() == name.lower()]
    except Exception as e:
        return jsonify({"error": "data store unavailable", "detail": str(e)}), 503
    if not rows:
        return jsonify({"error": "city not found"}), 404
    return jsonify(rows)


@app.route("/api/seasonal")
def seasonal_api():
    try:
        data = load_seasonal()
    except Exception as e:
        return jsonify({"error": "seasonal.tsv not available", "detail": str(e)}), 503
    out = {}
    for city, m in data.items():
        out[city] = {"monthly_avg_pm25": {str(k): v for k, v in sorted(m.items())},
                     "oct_nov_vs_jul_aug": uplift(m)}
    return jsonify(out)


import json as _json


def _load_forecast():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "forecast.json"), encoding="utf-8") as f:
        return _json.load(f)


@app.route("/forecast")
def forecast_page():
    return Response(read_ui("forecast.html"), mimetype="text/html")


@app.route("/api/forecast")
def forecast_all():
    try:
        return jsonify(_load_forecast())
    except Exception as e:
        return jsonify({"error": "forecast.json not available", "detail": str(e)}), 503


@app.route("/api/forecast/<name>")
def forecast_city(name):
    try:
        data = _load_forecast()
    except Exception as e:
        return jsonify({"error": "forecast.json not available", "detail": str(e)}), 503
    for city, v in data["cities"].items():
        if city.lower() == name.lower():
            return jsonify(v)
    return jsonify({"error": "city not found"}), 404



@app.route("/api/feed")
def api_feed():
    import live_feed
    return jsonify(live_feed.STATUS)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)
