import os, sys, time, subprocess, atexit, threading, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

SIM_PORT, APP_PORT, INTERVAL_MIN = 5555, 8000, 10
os.environ.update({
    "AWS_ENDPOINT_URL": "http://127.0.0.1:%d" % SIM_PORT,
    "AWS_ACCESS_KEY_ID": "testing",
    "AWS_SECRET_ACCESS_KEY": "testing",
    "AWS_REGION": "ap-south-1",
    "AWS_DEFAULT_REGION": "ap-south-1",
    "S3_VIEW_BUCKET": "airquality-local",
})

import boto3
from botocore.exceptions import ClientError


def safe(fn, **kw):
    try:
        fn(**kw)
    except ClientError as e:
        if e.response["Error"]["Code"] not in (
                "ResourceInUseException", "BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
            raise


print("1/4 Starting local AWS simulator (moto)...")
log = open("moto.log", "w")
sim = subprocess.Popen([sys.executable, "-m", "moto.server", "-p", str(SIM_PORT)],
                       stdout=log, stderr=subprocess.STDOUT)
atexit.register(sim.terminate)
sqs = boto3.client("sqs")
for _ in range(30):
    try:
        sqs.list_queues()
        break
    except Exception:
        time.sleep(1)
else:
    sys.exit("Simulator did not start. See moto.log")

print("2/4 Creating queue, bucket and tables...")
sqs.create_queue(QueueName="airquality-queue")
safe(boto3.client("s3").create_bucket, Bucket="airquality-local",
     CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
ddb = boto3.client("dynamodb")
safe(ddb.create_table, TableName="airmax-rushildaya-aq-measurements",
     AttributeDefinitions=[{"AttributeName": "composite_location", "AttributeType": "S"},
                           {"AttributeName": "timestamp_utc", "AttributeType": "N"}],
     KeySchema=[{"AttributeName": "composite_location", "KeyType": "HASH"},
                {"AttributeName": "timestamp_utc", "KeyType": "RANGE"}],
     BillingMode="PAY_PER_REQUEST")
safe(ddb.create_table, TableName="airmax-rushildaya-aq-aggregations",
     AttributeDefinitions=[{"AttributeName": "composite_location", "AttributeType": "S"},
                           {"AttributeName": "param", "AttributeType": "S"}],
     KeySchema=[{"AttributeName": "composite_location", "KeyType": "HASH"},
                {"AttributeName": "param", "KeyType": "RANGE"}],
     BillingMode="PAY_PER_REQUEST")

print("3/4 Fetching live air quality (Open-Meteo, CAMS model data)...")
import live_feed
live_feed.STATUS["mode"] = "live"
live_feed.STATUS["interval_min"] = INTERVAL_MIN
live_feed.poll_once()
if live_feed.STATUS["last_ok"] is None:
    print("WARNING: first fetch failed:", live_feed.STATUS["last_error"])
    print("Check your internet. For the offline sample demo use: python start.py")
threading.Thread(target=live_feed.run_forever, args=(INTERVAL_MIN * 60,), daemon=True).start()

print("4/4 Starting dashboard at http://127.0.0.1:%d  (Ctrl+C to stop)" % APP_PORT)
from app3 import app
threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:%d" % APP_PORT)).start()
app.run(host="127.0.0.1", port=APP_PORT)
