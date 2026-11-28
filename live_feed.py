import io, json, time, threading, contextlib
import urllib.request, urllib.parse, urllib.error
from datetime import datetime, timedelta, timezone

import boto3

API = "https://air-quality-api.open-meteo.com/v1/air-quality"
QUEUE_NAME = "airquality-queue"
CITIES = [
    ("Delhi", 28.6139, 77.2090),
    ("Ludhiana", 30.9010, 75.8573),
    ("Amritsar", 31.6340, 74.8723),
    ("Patiala", 30.3398, 76.3869),
    ("Chandigarh", 30.7333, 76.7794),
    ("Jalandhar", 31.3260, 75.5762),
]

STATUS = {"mode": "none", "state": "not started", "last_ok": None, "last_error": None,
          "data_time_utc": None, "polls": 0, "aqi": {}, "interval_min": None,
          "source": "Open-Meteo Air Quality API (Copernicus CAMS model data)"}
_lock = threading.Lock()
_unit = None


def unit():
    global _unit
    if _unit is None:
        from src import VALIDATION_CONFIGURATION
        vals = VALIDATION_CONFIGURATION["unit"]["accepted_values"]
        _unit = next((u for u in vals if "g/m" in u), vals[0])
    return _unit


def _get(params):
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "airwatch-student-project/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def fetch_city(lat, lon):
    base = {"latitude": lat, "longitude": lon, "current": "pm2_5,pm10,us_aqi", "timezone": "GMT"}
    try:
        data = _get(dict(base, hourly="pm2_5,pm10", past_days=1, forecast_days=1))
    except urllib.error.HTTPError:
        data = _get(base)
    cur = data["current"]
    cur_dt = datetime.strptime(cur["time"], "%Y-%m-%dT%H:%M")
    readings = {}
    h = data.get("hourly") or {}
    for t, a, b in zip(h.get("time", []), h.get("pm2_5", []), h.get("pm10", [])):
        dt = datetime.strptime(t, "%Y-%m-%dT%H:%M")
        if cur_dt - timedelta(hours=3) <= dt <= cur_dt and a is not None and b is not None:
            readings[dt] = (a, b)
    if cur.get("pm2_5") is not None and cur.get("pm10") is not None:
        readings[cur_dt] = (cur["pm2_5"], cur["pm10"])
    if not readings:
        raise ValueError("no PM values returned")
    return sorted(readings.items()), cur.get("us_aqi"), cur_dt


def message(city, lat, lon, dt, param, value):
    local = dt + timedelta(hours=5, minutes=30)
    attrs = {
        "country": "IN", "unit": unit(),
        "date_utc": dt.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "date_local": local.strftime("%Y-%m-%dT%H:%M:%S+05:30"),
        "city": city, "sourceType": "model", "parameter": param,
        "latitude": str(lat), "location": "Model grid cell",
        "sourceName": "Open-Meteo CAMS", "value": str(value), "longitude": str(lon),
    }
    return json.dumps({"MessageAttributes": {k: {"Type": "String", "Value": v} for k, v in attrs.items()}})


def process(sqs, qurl):
    from lambda_function import lambda_handler
    while True:
        msgs = sqs.receive_message(QueueUrl=qurl, MaxNumberOfMessages=10, WaitTimeSeconds=1).get("Messages", [])
        if not msgs:
            break
        event = {"Records": [{"body": m["Body"]} for m in msgs]}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                lambda_handler(event)
        except Exception as e:
            STATUS["last_error"] = "handler: " + str(e)[:200]
        for m in msgs:
            sqs.delete_message(QueueUrl=qurl, ReceiptHandle=m["ReceiptHandle"])


def poll_once():
    if not _lock.acquire(blocking=False):
        return
    try:
        STATUS["polls"] += 1
        sqs = boto3.client("sqs")
        qurl = sqs.get_queue_url(QueueName=QUEUE_NAME)["QueueUrl"]
        sent, aqi, times, failed = 0, {}, [], []
        for name, lat, lon in CITIES:
            try:
                readings, us_aqi, cur_dt = fetch_city(lat, lon)
            except Exception as e:
                failed.append("%s: %s" % (name, e))
                continue
            for dt, (pm25, pm10) in readings:
                sqs.send_message(QueueUrl=qurl, MessageBody=message(name, lat, lon, dt, "pm2.5", pm25))
                # +1 second so PM2.5 and PM10 get different table keys
                sqs.send_message(QueueUrl=qurl, MessageBody=message(name, lat, lon, dt + timedelta(seconds=1), "pm10", pm10))
                sent += 2
            if us_aqi is not None:
                aqi[name] = us_aqi
            times.append(cur_dt)
        if sent == 0:
            raise RuntimeError("no data fetched: " + "; ".join(failed)[:200])
        process(sqs, qurl)
        STATUS.update(mode="live", state="ok", aqi=aqi,
                      last_ok=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      data_time_utc=max(times).strftime("%Y-%m-%dT%H:%M:00"),
                      last_error=("; ".join(failed)[:300] or None))
        print("[live] %s  %d cities, %d messages, data time %s UTC" % (
            datetime.now().strftime("%H:%M:%S"), len(times), sent, max(times).strftime("%H:%M")),
            file=__import__("sys").__stderr__)
    except Exception as e:
        STATUS["state"] = "error"
        STATUS["last_error"] = str(e)[:300]
        print("[live] poll failed:", str(e)[:200], file=__import__("sys").__stderr__)
    finally:
        _lock.release()


def run_forever(interval_seconds):
    while True:
        time.sleep(interval_seconds)
        poll_once()
