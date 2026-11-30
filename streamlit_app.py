"""AirWatch North India: Streamlit app.

Tabs: Live monitor, Seasonal analysis, Forecast, Architecture.

The live pipeline runs inside this app on a simulated AWS (moto):
  Open-Meteo feed -> SQS queue -> Lambda handler -> DynamoDB tables -> S3 page
The Seasonal and Forecast tabs read seasonal.tsv and forecast.json (built from the
Kaggle 'Air Quality Data in India' dataset with the MapReduce job and forecast_build.py).
"""
import json
import os
import sys
import threading
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

# dummy credentials: only used by the in-process AWS simulator
os.environ.update({
    "AWS_ACCESS_KEY_ID": "testing",
    "AWS_SECRET_ACCESS_KEY": "testing",
    "AWS_REGION": "ap-south-1",
    "AWS_DEFAULT_REGION": "ap-south-1",
    "S3_VIEW_BUCKET": "airquality-local",
})

import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(page_title="AirWatch North India", page_icon="🌫️", layout="wide")

import inspect

_HAS_ARROW = "delta_arrow" in inspect.signature(st.metric).parameters


def metric(col, label, value, delta=None):
    """st.metric without the up/down arrow, so a text note is not read as a change."""
    kw = {"delta_color": "off"}
    if _HAS_ARROW:
        kw["delta_arrow"] = "off"
    col.metric(label, value, delta, **kw)


POLL_MINUTES = 10
QUEUE_NAME = "airquality-queue"
MOCK_FILE = os.path.join(HERE, "mock_data", "mock_data_india.json")
SEASONAL_FILE = os.path.join(HERE, "seasonal.tsv")
FORECAST_FILE = os.path.join(HERE, "forecast.json")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
CATS = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]
PM25_EDGES = [0, 30, 60, 90, 120, 250]
AQI_BREAKPOINTS = {
    "PM2.5": [
        (0, 30, 0, 50),
        (30, 60, 51, 100),
        (60, 90, 101, 200),
        (90, 120, 201, 300),
        (120, 250, 301, 400),
        (250, 500, 401, 500),
    ],
    "PM10": [
        (0, 50, 0, 50),
        (50, 100, 51, 100),
        (100, 250, 101, 200),
        (250, 350, 201, 300),
        (350, 430, 301, 400),
        (430, 600, 401, 500),
    ],
}
HEALTH = {
    "Good": "Minimal impact.",
    "Satisfactory": "May cause minor breathing discomfort to sensitive people.",
    "Moderate": "May cause breathing discomfort to people with lung disease such as asthma, "
                "and discomfort to people with heart disease, children and older adults.",
    "Poor": "May cause breathing discomfort to most people on prolonged exposure.",
    "Very Poor": "May cause respiratory illness on prolonged exposure.",
    "Severe": "Affects healthy people and seriously impacts those with existing diseases.",
}


# ------------------------------------------------------------------ pipeline
@st.cache_resource(show_spinner="Starting the pipeline (queue, function, database, storage)...")
def start_pipeline():
    """Create the simulated cloud services once, load data, and keep polling."""
    import boto3
    from moto import mock_aws

    from src.config import AGGREGATIONS_TABLE, MEASUREMENTS_TABLE, S3_VIEW_BUCKET

    mock = mock_aws()
    mock.start()

    sqs = boto3.client("sqs")
    sqs.create_queue(QueueName=QUEUE_NAME)
    boto3.client("s3").create_bucket(
        Bucket=S3_VIEW_BUCKET,
        CreateBucketConfiguration={"LocationConstraint": "ap-south-1"},
    )
    ddb = boto3.client("dynamodb")
    ddb.create_table(
        TableName=MEASUREMENTS_TABLE,
        AttributeDefinitions=[
            {"AttributeName": "composite_location", "AttributeType": "S"},
            {"AttributeName": "timestamp_utc", "AttributeType": "N"},
        ],
        KeySchema=[
            {"AttributeName": "composite_location", "KeyType": "HASH"},
            {"AttributeName": "timestamp_utc", "KeyType": "RANGE"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    ddb.create_table(
        TableName=AGGREGATIONS_TABLE,
        AttributeDefinitions=[
            {"AttributeName": "composite_location", "AttributeType": "S"},
            {"AttributeName": "param", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "composite_location", "KeyType": "HASH"},
            {"AttributeName": "param", "KeyType": "RANGE"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )

    import live_feed

    live_feed.STATUS["mode"] = "live"
    live_feed.STATUS["interval_min"] = POLL_MINUTES
    live_feed.poll_once()

    if live_feed.STATUS["last_ok"] is None:
        # live API not reachable: fall back to the bundled sample readings
        from lambda_function import lambda_handler

        with open(MOCK_FILE) as f:
            records = json.load(f)["mock_data"]
        url = sqs.get_queue_url(QueueName=QUEUE_NAME)["QueueUrl"]
        for record in records:
            sqs.send_message(QueueUrl=url, MessageBody=json.dumps(record))
        while True:
            msgs = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10).get("Messages", [])
            if not msgs:
                break
            lambda_handler({"Records": [{"body": m["Body"]} for m in msgs]})
            for m in msgs:
                sqs.delete_message(QueueUrl=url, ReceiptHandle=m["ReceiptHandle"])
        live_feed.STATUS["mode"] = "sample"
        live_feed.STATUS["state"] = "sample data (live feed unreachable)"

    threading.Thread(target=live_feed.run_forever, args=(POLL_MINUTES * 60,), daemon=True).start()
    return live_feed


# ------------------------------------------------------------------ helpers
def category(param, value):
    from app import category as _category

    return _category(param, value)


def sub_index(param, value):
    """Calculate the CPCB sub-index for PM2.5 or PM10."""
    bands = AQI_BREAKPOINTS.get(param)
    if not bands or value is None:
        return None
    val = max(0.0, float(value))
    for c_lo, c_hi, i_lo, i_hi in bands:
        if val <= c_hi:
            return round(i_lo + ((i_hi - i_lo) / (c_hi - c_lo)) * (val - c_lo))
    c_lo, c_hi, i_lo, i_hi = bands[-1]
    return round(i_lo + ((i_hi - i_lo) / (c_hi - c_lo)) * (val - c_lo))


def aqi_category(aqi):
    """Map numeric AQI to CPCB category name."""
    if aqi <= 50:
        return "Good"
    if aqi <= 100:
        return "Satisfactory"
    if aqi <= 200:
        return "Moderate"
    if aqi <= 300:
        return "Poor"
    if aqi <= 400:
        return "Very Poor"
    return "Severe"


def compute_city_aqi(city_df):
    """Return (overall_aqi, category, dominant_pollutant) for a city's rows."""
    subs = {}
    for _, r in city_df.iterrows():
        si = sub_index(r["Pollutant"], r["Value"])
        if si is not None:
            subs[r["Pollutant"]] = si
    if not subs:
        return None, None, None
    dominant = max(subs, key=subs.get)
    overall = subs[dominant]
    return overall, aqi_category(overall), dominant


def color_of(cat):
    from app import COLORS

    return COLORS[cat]


def text_color(cat):
    from app import WHITE_TEXT

    return "#fff" if cat in WHITE_TEXT else "#000"


def badge(cat):
    return (f"<span style='background:{color_of(cat)};color:{text_color(cat)};padding:2px 10px;"
            f"border-radius:10px;font-size:13px'>{cat}</span>")


def band_layer(ymax):
    """Background bands for the CPCB PM2.5 categories."""
    from app import COLORS

    edges = PM25_EDGES + [max(ymax, PM25_EDGES[-1] + 1)]
    rows = []
    for i, name in enumerate(CATS):
        lo, hi = edges[i], edges[i + 1]
        if lo >= ymax:
            break
        rows.append({"cat": name, "lo": lo, "hi": min(hi, ymax)})
    scale = alt.Scale(domain=CATS, range=[COLORS[c] for c in CATS])
    return alt.Chart(pd.DataFrame(rows)).mark_rect(opacity=0.14).encode(
        y=alt.Y("lo:Q", title=None, scale=alt.Scale(domain=[0, ymax])),
        y2="hi:Q",
        color=alt.Color("cat:N", scale=scale, legend=None),
    )


def load_live_rows():
    from src.models.aggregratedmeasurement import AggregatedMeasurement

    rows = []
    for a in AggregatedMeasurement.get_all_aggregations():
        rows.append({
            "City": a.city,
            "Pollutant": a.param,
            "Value": round(a.aggregated_value, 1),
            "Unit": a.unit,
            "Category": category(a.param, a.aggregated_value),
            "Readings": a.number_of_measurements_in_window,
            "Updated (local)": a.lastest_measurement_time_local,
        })
    rows.sort(key=lambda r: (r["City"], r["Pollutant"]))
    return rows


@st.cache_data
def load_seasonal():
    data = {}
    with open(SEASONAL_FILE, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 3:
                continue
            key, avg, _n = parts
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


@st.cache_data
def load_forecast():
    with open(FORECAST_FILE, encoding="utf-8") as f:
        return json.load(f)


def month_label(ym):
    y, m = ym.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def default_index(options, preferred):
    for name in preferred:
        if name in options:
            return options.index(name)
    return 0


# ------------------------------------------------------------------ header
live_feed = start_pipeline()

st.title("🌫️ AirWatch North India")
st.caption("Cloud-native air quality intelligence · UCS531 Cloud Computing")

tab_live, tab_seasonal, tab_forecast, tab_arch = st.tabs(
    ["Live monitor", "Seasonal analysis", "Forecast", "Architecture"]
)


# ------------------------------------------------------------------ live tab
@st.fragment(run_every="30s")
def live_dashboard():
    s = live_feed.STATUS
    if s.get("mode") == "live" and s.get("last_ok"):
        st.success(
            f"Live data: Open-Meteo / Copernicus CAMS model estimates, refreshed every "
            f"{POLL_MINUTES} minutes. Last successful poll (UTC): {s['last_ok']}"
        )
    else:
        st.warning(
            "Sample data: the live feed could not be reached, so the pipeline is running on "
            "illustrative sample readings."
        )

    rows = load_live_rows()
    if not rows:
        st.info("No data yet. Please wait a moment.")
        return
    df = pd.DataFrame(rows)
    pm25 = df[df["Pollutant"] == "PM2.5"]

    st.subheader("Air quality across North Indian cities")
    st.write(
        "Readings flow through a serverless pipeline (SQS, Lambda handler, DynamoDB, S3) and are "
        "aggregated into 3-hour averages. Categories follow CPCB AQI breakpoints (indicative)."
    )

    if not pm25.empty:
        worst = pm25.loc[pm25["Value"].idxmax()]
        best = pm25.loc[pm25["Value"].idxmin()]
        c1, c2, c3, c4 = st.columns(4)
        metric(c1, "Highest PM2.5", f"{worst['City']}", f"{worst['Value']} µg/m³ · {worst['Category']}")
        metric(c2, "Lowest PM2.5", f"{best['City']}", f"{best['Value']} µg/m³ · {best['Category']}")
        c3.metric("Cities tracked", df["City"].nunique())
        c4.metric("Averaging window", "3 hours")

    cities = sorted(df["City"].unique())
    st.subheader("City status")
    city = st.selectbox("Select a city", cities, index=default_index(cities, ["Amritsar", "Delhi"]),
                        key="live_city")
    sel = df[df["City"] == city]
    overall_aqi, overall_cat, dominant_pollutant = compute_city_aqi(sel)

    cols = st.columns(len(sel) + 1)

    if overall_aqi is not None:
        with cols[0].container(border=True):
            st.markdown("**Overall AQI**")
            st.markdown(f"<span style='font-size:34px;font-weight:700'>{overall_aqi}</span>",
                        unsafe_allow_html=True)
            st.markdown(badge(overall_cat), unsafe_allow_html=True)
            st.progress(min(overall_aqi / 500.0, 1.0))
            st.caption(f"Prominent pollutant: {dominant_pollutant}")

    for col, (_, r) in zip(cols[1:], sel.iterrows()):
        with col.container(border=True):
            st.markdown(f"**{r['Pollutant']}**")
            st.markdown(f"<span style='font-size:34px;font-weight:700'>{r['Value']}</span> {r['Unit']}",
                        unsafe_allow_html=True)
            st.markdown(badge(r["Category"]), unsafe_allow_html=True)
            st.progress(min(r["Value"] / 450.0, 1.0))
            st.caption(f"{r['Readings']} readings in window · updated {r['Updated (local)']}")

    if overall_cat:
        st.info(HEALTH[overall_cat])
    elif not sel[sel['Pollutant'] == 'PM2.5'].empty:
        st.info(HEALTH[sel[sel['Pollutant'] == 'PM2.5'].iloc[0]['Category']])
    else:
        st.info("No PM2.5 reading for this city yet.")

    st.subheader("All cities")
    grid = st.columns(3)
    for i, name in enumerate(cities):
        city_rows = df[df["City"] == name]
        c_aqi, c_cat, c_dom = compute_city_aqi(city_rows)
        with grid[i % 3].container(border=True):
            st.markdown(f"**{name}**")
            if c_aqi is not None:
                st.markdown(
                    f"AQI: **{c_aqi}** &nbsp; {badge(c_cat)} &nbsp; "
                    f"<span style='color:#666;font-size:12px'>({c_dom})</span>",
                    unsafe_allow_html=True,
                )
            for _, r in city_rows.iterrows():
                st.markdown(
                    f"{r['Pollutant']}: **{r['Value']}** {r['Unit']} &nbsp; {badge(r['Category'])}",
                    unsafe_allow_html=True,
                )

    if not pm25.empty:
        st.subheader("Ranking by PM2.5")
        from app import COLORS

        order = pm25.sort_values("Value", ascending=False)["City"].tolist()
        chart = alt.Chart(pm25).mark_bar().encode(
            x=alt.X("City:N", sort=order, title=None),
            y=alt.Y("Value:Q", title="PM2.5 3-hour average (µg/m³)"),
            color=alt.Color("Category:N", scale=alt.Scale(domain=CATS, range=[COLORS[c] for c in CATS]),
                            legend=alt.Legend(title="CPCB category")),
            tooltip=["City", "Value", "Category"],
        ).properties(height=320)
        st.altair_chart(chart, use_container_width=True)

    with st.expander("All data (table)"):
        st.dataframe(df, hide_index=True)
    st.caption(f"Page refreshed {datetime.now().strftime('%H:%M:%S')}")


with tab_live:
    live_dashboard()


# ------------------------------------------------------------------ seasonal tab
with tab_seasonal:
    from app import COLORS, WHITE_TEXT

    seasonal = load_seasonal()
    st.subheader("Seasonal PM2.5 patterns, 2015-2020")
    st.write(
        "Monthly average PM2.5 per city, computed with a MapReduce job (mapper, shuffle/sort, "
        "reducer) over the Kaggle 'Air Quality Data in India' dataset. Colours follow CPCB PM2.5 "
        "categories (indicative)."
    )
    cities_s = sorted(seasonal)
    city_s = st.selectbox("Select a city", cities_s, index=default_index(cities_s, ["Amritsar", "Delhi"]),
                          key="seasonal_city")
    m = seasonal[city_s]
    peak_m = max(m, key=m.get)
    low_m = min(m, key=m.get)
    u = uplift(m)
    k1, k2, k3 = st.columns(3)
    metric(k1, "Most polluted month", MONTHS[peak_m - 1], f"{m[peak_m]:.0f} µg/m³")
    metric(k2, "Cleanest month", MONTHS[low_m - 1], f"{m[low_m]:.0f} µg/m³")
    metric(k3, "Oct-Nov vs Jul-Aug", f"{u}×" if u else "n/a", "winter rise")

    sdf = pd.DataFrame({"Month": [MONTHS[k - 1] for k in sorted(m)], "PM25": [m[k] for k in sorted(m)]})
    ymax = max(120, int(max(m.values()) * 1.1 // 50 + 1) * 50)
    line = alt.Chart(sdf).mark_line(point=True, color="#3b6fe0", strokeWidth=2.5).encode(
        x=alt.X("Month:N", sort=MONTHS, title=None),
        y=alt.Y("PM25:Q", scale=alt.Scale(domain=[0, ymax]), title="Monthly average PM2.5 (µg/m³)"),
        tooltip=["Month", alt.Tooltip("PM25:Q", format=".1f", title="PM2.5")],
    )
    st.altair_chart((band_layer(ymax) + line).properties(height=340), use_container_width=True)
    st.caption(
        "PM2.5 climbs sharply from the monsoon months (Jul-Aug, the cleanest period) to Oct-Nov in "
        "most cities. The rise is consistent with winter conditions and crop-residue burning, but "
        "this data alone does not prove the cause."
    )

    st.subheader("All cities, month by month")
    ranked = sorted(seasonal.items(), key=lambda kv: (uplift(kv[1]) or 0), reverse=True)
    table = pd.DataFrame(
        [{**{"City": c}, **{MONTHS[k - 1]: v.get(k) for k in range(1, 13)}, "Oct-Nov vs Jul-Aug": uplift(v)}
         for c, v in ranked]
    ).set_index("City")

    def paint(frame):
        css = pd.DataFrame("", index=frame.index, columns=frame.columns)
        for col in MONTHS:
            for idx in frame.index:
                v = frame.at[idx, col]
                if pd.notna(v):
                    cat = category("PM2.5", v)
                    css.at[idx, col] = f"background-color:{COLORS[cat]};color:{'#fff' if cat in WHITE_TEXT else '#000'}"
        return css

    styled = table.style.apply(paint, axis=None).format(
        {**{c: "{:.0f}" for c in MONTHS}, "Oct-Nov vs Jul-Aug": "{:.2f}×"}, na_rep="-"
    )
    st.dataframe(styled, height=520)


# ------------------------------------------------------------------ forecast tab
with tab_forecast:
    fc = load_forecast()
    fcities = sorted(fc["cities"])
    st.subheader("PM2.5 forecast by city")
    st.write(
        "A seasonal regression is fitted on monthly averages from 2017-2019 (one model per city) "
        f"and projects the 12 months from {month_label(fc['meta']['forecast_start'])}. "
        "Hollow dots show the same calendar month in 2019, the last full year in the dataset."
    )

    st.markdown("#### Forecast a specific month")
    p1, p2 = st.columns(2)
    city_f = p1.selectbox("City", fcities, index=default_index(fcities, ["Amritsar", "Delhi"]), key="fc_city")
    cdata = fc["cities"][city_f]
    months_f = [x["month"] for x in cdata["forecast"]]
    month_f = p2.selectbox("Month", months_f, format_func=month_label, key="fc_month")

    point = next(x for x in cdata["forecast"] if x["month"] == month_f)
    cat = category("PM2.5", point["value"])
    avg = sum(x["value"] for x in cdata["forecast"]) / len(cdata["forecast"])
    diff = (point["value"] / avg - 1) * 100
    peers = sorted(
        ((n, next(x["value"] for x in v["forecast"] if x["month"] == month_f))
         for n, v in fc["cities"].items() if any(x["month"] == month_f for x in v["forecast"])),
        key=lambda t: -t[1],
    )
    rank = [n for n, _ in peers].index(city_f) + 1

    r1, r2, r3, r4 = st.columns(4)
    metric(r1, f"Expected PM2.5, {month_label(month_f)}", f"{point['value']:.0f} µg/m³", cat)
    metric(r2, "Likely range (about 95%)", f"{point['low']:.0f} to {point['high']:.0f}", "µg/m³")
    metric(r3, f"Versus {city_f} average", f"{diff:+.0f}%", f"average {avg:.0f} µg/m³")
    metric(r4, "Rank among cities", f"#{rank} of {len(peers)}", "1 = highest PM2.5")
    st.info(HEALTH[cat])
    ref = cdata.get("actual", {}).get(month_f)
    note = []
    if ref is not None:
        note.append(f"Same calendar month in 2019 (last year in the dataset): {ref:.0f} µg/m³.")
    if cdata.get("backtest_mae_2019") is not None:
        note.append(f"This city's 2019 backtest error: {cdata['backtest_mae_2019']:.1f} µg/m³.")
    if note:
        st.caption(" ".join(note))

    st.markdown("#### Forecast chart")
    city_chart = st.selectbox("City for chart", fcities, index=fcities.index(city_f), key="fc_chart_city")
    cd = fc["cities"][city_chart]
    labels = [month_label(x["month"]) for x in cd["forecast"]]
    fdf = pd.DataFrame({
        "Month": labels,
        "Forecast": [x["value"] for x in cd["forecast"]],
        "Low": [x["low"] for x in cd["forecast"]],
        "High": [x["high"] for x in cd["forecast"]],
    })
    fdf["Category"] = [category("PM2.5", v) for v in fdf["Forecast"]]
    adf = pd.DataFrame({
        "Month": [month_label(k) for k in cd.get("actual", {})],
        "2019 same month": list(cd.get("actual", {}).values()),
    })
    top = max(list(fdf["High"]) + list(adf["2019 same month"]) + [120])
    ymax_f = int(top * 1.08 // 50 + 1) * 50
    x_enc = alt.X("Month:N", sort=labels, title=None)
    band = alt.Chart(fdf).mark_area(opacity=0.25, color="#8b5cf6").encode(
        x=x_enc, y=alt.Y("Low:Q", title="Monthly mean PM2.5 (µg/m³)", scale=alt.Scale(domain=[0, ymax_f])), y2="High:Q")
    fline = alt.Chart(fdf).mark_line(color="#8b5cf6", strokeDash=[6, 4], strokeWidth=2.4).encode(
        x=x_enc, y=alt.Y("Forecast:Q", title=None))
    fdots = alt.Chart(fdf).mark_circle(size=90, stroke="#222", strokeWidth=1).encode(
        x=x_enc, y=alt.Y("Forecast:Q", title=None),
        color=alt.Color("Category:N", scale=alt.Scale(domain=CATS, range=[color_of(c) for c in CATS]),
                        legend=alt.Legend(title="CPCB category")),
        tooltip=["Month", "Forecast", "Low", "High", "Category"])
    layers = band_layer(ymax_f) + band + fline + fdots
    if not adf.empty:
        layers = layers + alt.Chart(adf).mark_point(shape="circle", size=110, filled=False,
                                                    color="#111", strokeWidth=2).encode(
            x=x_enc, y=alt.Y("2019 same month:Q", title=None), tooltip=["Month", "2019 same month"])
    st.caption(f"{city_chart}: monthly mean PM2.5 (µg/m³), {labels[0]} to {labels[-1]}")
    st.altair_chart(layers.properties(height=360), use_container_width=True)
    st.caption("Purple dashed line: forecast, shaded band about 95% range. Hollow dots: same month in 2019.")

    st.markdown("#### How accurate is it?")
    e = fc["evaluation"]
    acc = pd.DataFrame({
        "Method": ["Seasonal regression, no trend (ours)", "Same month, previous year",
                   "Average of that month in training years"],
        "MAE (µg/m³)": [e["model_mae"], e["seasonal_naive_mae"], e["month_avg_mae"]],
    })
    st.dataframe(acc, hide_index=True)
    st.caption(
        f"Backtest on {e['test_period']}, {e['n_cities']} cities. MAE is the average gap between "
        "predicted and observed monthly PM2.5 (lower is better)."
    )
    st.warning(
        "This is a seasonal projection, not a prediction of actual future readings. The model "
        "learned the yearly pattern from 2017-2019 and the dataset ends in mid-2020, so values from "
        "Dec 2026 onward assume that pattern repeats."
    )


# ------------------------------------------------------------------ architecture tab
with tab_arch:
    st.subheader("System architecture")
    st.write(
        "The live path is event-driven: a feed puts readings on a queue, a serverless handler "
        "processes them, and the results are stored and served to the dashboard. "
        "The seasonal and forecast views come from a batch analysis of the Kaggle dataset."
    )
    st.graphviz_chart(
        """
digraph G {
  rankdir=LR; nodesep=0.35; ranksep=0.5;
  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11,
        fillcolor="#eef3ff", color="#4a6cf7"];
  edge [color="#555555"];

  subgraph cluster_live { label="Live pipeline (event-driven)"; fontname="Helvetica"; color="#999999";
    api  [label="Open-Meteo\nAir Quality API\n(Copernicus CAMS)", fillcolor="#fff4e0", color="#e0a030"];
    feed [label="Feed script\n(polls every 10 min)"];
    sqs  [label="Message queue\n(Amazon SQS)"];
    fn   [label="Serverless handler\n(AWS Lambda)\nvalidate - aggregate - render"];
    meas [label="DynamoDB\nmeasurements", shape=cylinder];
    agg  [label="DynamoDB\naggregations\n(3-hour averages)", shape=cylinder];
    s3   [label="Object storage\n(Amazon S3)\nstatic HTML page", shape=folder];
    api -> feed -> sqs -> fn;
    fn -> meas; fn -> agg; fn -> s3;
  }

  subgraph cluster_batch { label="Batch analysis (Kaggle 2015-2020)"; fontname="Helvetica"; color="#999999";
    kag [label="Kaggle dataset\ncity_day.csv", fillcolor="#fff4e0", color="#e0a030"];
    mr  [label="MapReduce job\nmapper - shuffle/sort - reducer"];
    tsv [label="seasonal.tsv\nmonthly.tsv", shape=note];
    fcm [label="Forecast model\nseasonal regression"];
    fj  [label="forecast.json", shape=note];
    kag -> mr -> tsv -> fcm -> fj;
  }

  dash [label="Dashboard\n(Streamlit / Flask + REST API)", fillcolor="#e6f7ec", color="#2e9e5b"];
  user [label="User", shape=ellipse, fillcolor="#ffffff", color="#555555"];
  agg -> dash; tsv -> dash; fj -> dash;
  dash -> user; s3 -> user [style=dashed, label="public page"];
}
"""
    )
    st.markdown(
        """
| Component | Role |
| --- | --- |
| Open-Meteo feed | Fetches PM2.5 and PM10 model estimates for six North Indian cities every 10 minutes |
| Message queue (SQS) | Buffers readings so none are lost while they are processed |
| Serverless handler (Lambda) | Validates each reading, stores it, recomputes the 3-hour average, regenerates the page |
| DynamoDB | Two tables: raw measurements, and the latest 3-hour aggregation per city and pollutant |
| Object storage (S3) | Holds the generated static HTML page |
| MapReduce job | Computes monthly averages from the Kaggle dataset |
| Forecast model | Seasonal regression fitted on 2017-2019, one model per city |
| Dashboard | Streamlit app (this page) and a Flask REST API in the repository |
        """
    )
    st.info(
        "In this deployment the AWS services are simulated in-process with moto, because the "
        "team's AWS account was blocked by an organisation policy. The code is the same as the "
        "AWS deployment version."
    )
