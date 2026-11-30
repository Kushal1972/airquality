"""Streamlit dashboard for the North India Air Quality Monitor.

The project's real pipeline runs inside this app on a simulated AWS (moto):
  Open-Meteo feed -> SQS queue -> Lambda handler -> DynamoDB tables -> S3 page
The dashboard then reads the 3-hour averages from the DynamoDB aggregations table.
"""
import json
import os
import sys
import threading
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

# dummy credentials: they are only used by the in-process AWS simulator
os.environ.update({
    "AWS_ACCESS_KEY_ID": "testing",
    "AWS_SECRET_ACCESS_KEY": "testing",
    "AWS_REGION": "ap-south-1",
    "AWS_DEFAULT_REGION": "ap-south-1",
    "S3_VIEW_BUCKET": "airquality-local",
})

import pandas as pd
import streamlit as st

st.set_page_config(page_title="North India Air Quality", page_icon="🌫️", layout="wide")

POLL_MINUTES = 10
QUEUE_NAME = "airquality-queue"
MOCK_FILE = os.path.join(HERE, "mock_data", "mock_data_india.json")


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


def load_rows():
    from app import category
    from src.models.aggregratedmeasurement import AggregatedMeasurement

    rows = []
    for a in AggregatedMeasurement.get_all_aggregations():
        rows.append({
            "City": a.city,
            "Pollutant": a.param,
            "Value": round(a.aggregated_value, 1),
            "Unit": a.unit,
            "Category": category(a.param, a.aggregated_value),
            "Readings in window": a.number_of_measurements_in_window,
            "Window (h)": a.aggregation_window_hours,
            "Last updated (local)": a.lastest_measurement_time_local,
        })
    rows.sort(key=lambda r: (r["City"], r["Pollutant"]))
    return rows


def badge(category_name):
    from app import COLORS, WHITE_TEXT

    color = COLORS[category_name]
    text = "#fff" if category_name in WHITE_TEXT else "#000"
    return (f"<span style='background:{color};color:{text};padding:2px 10px;"
            f"border-radius:10px;font-size:13px'>{category_name}</span>")


live_feed = start_pipeline()

st.title("🌫️ Air Quality Monitor: North Indian Cities")
st.caption(
    "Pipeline: Open-Meteo feed → SQS queue → Lambda handler → DynamoDB → S3, "
    "running on a simulated AWS (moto) inside this app. "
    "Categories follow CPCB AQI breakpoints on 3-hour averages (indicative)."
)


@st.fragment(run_every="30s")
def dashboard():
    rows = load_rows()
    if not rows:
        st.info("No data yet. Please refresh in a moment.")
        return

    df = pd.DataFrame(rows)
    pm25 = df[df["Pollutant"] == "PM2.5"]
    if not pm25.empty:
        worst = pm25.loc[pm25["Value"].idxmax()]
        c1, c2, c3 = st.columns(3)
        c1.metric("Highest PM2.5 right now", f"{worst['City']}: {worst['Value']} µg/m³")
        c2.metric("Category", worst["Category"])
        c3.metric("Cities tracked", df["City"].nunique())

    st.subheader("Current 3-hour averages")
    cities = sorted(df["City"].unique())
    columns = st.columns(3)
    for i, city in enumerate(cities):
        with columns[i % 3].container(border=True):
            st.markdown(f"**{city}**")
            for _, r in df[df["City"] == city].iterrows():
                st.markdown(
                    f"{r['Pollutant']}: **{r['Value']}** {r['Unit']} &nbsp; {badge(r['Category'])}",
                    unsafe_allow_html=True,
                )
            st.caption(f"Updated: {df[df['City'] == city].iloc[0]['Last updated (local)']}")

    st.subheader("PM2.5 and PM10 by city")
    chart = df.pivot(index="City", columns="Pollutant", values="Value")
    st.bar_chart(chart)

    with st.expander("All data (table)"):
        st.dataframe(df, hide_index=True)

    st.caption(f"Page refreshed {datetime.now().strftime('%H:%M:%S')}")


dashboard()

with st.expander("Pipeline status"):
    s = live_feed.STATUS
    st.write({
        "mode": s.get("mode"),
        "state": s.get("state"),
        "polls": s.get("polls"),
        "last successful poll (UTC)": s.get("last_ok"),
        "latest data time (UTC)": s.get("data_time_utc"),
        "last error": s.get("last_error"),
        "source": s.get("source"),
    })

with st.expander("How it works"):
    st.markdown(
        """
1. A feed polls the **Open-Meteo Air Quality API** (Copernicus CAMS model data) every 10 minutes
   and sends each reading to a **message queue**.
2. A **Lambda handler** validates each reading and saves it to the **measurements** table.
3. For each city and pollutant, it recomputes the **3-hour average** into the **aggregations** table.
4. It also regenerates a static HTML page in **object storage**.
5. This dashboard reads the aggregations table and shows the CPCB category for each average.
        """
    )
