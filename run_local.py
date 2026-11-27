import json
import boto3
from lambda_function import lambda_handler

QUEUE_NAME = "airquality-queue"
MOCK_FILE = "mock_data/mock_data_india.json"

sqs = boto3.client("sqs")
queue_url = sqs.get_queue_url(QueueName=QUEUE_NAME)["QueueUrl"]

# producer: send mock air quality readings to the SQS queue
with open(MOCK_FILE) as f:
    records = json.load(f)["mock_data"]
for record in records:
    sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps(record))
print(f"Sent {len(records)} messages to SQS")

# consumer: read from the queue and call the Lambda handler like AWS would
total = 0
while True:
    resp = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=1)
    messages = resp.get("Messages", [])
    if not messages:
        break
    event = {"Records": [{"body": m["Body"]} for m in messages]}
    print(lambda_handler(event))
    for m in messages:
        sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=m["ReceiptHandle"])
    total += len(messages)
print(f"Processed {total} messages")
