#!/bin/bash
# Recreates the local AWS simulator resources (run after starting: moto_server -p 5555)
export AWS_ENDPOINT_URL=http://127.0.0.1:5555
export AWS_ACCESS_KEY_ID=testing
export AWS_SECRET_ACCESS_KEY=testing
export AWS_REGION=ap-south-1
export AWS_DEFAULT_REGION=ap-south-1
export S3_VIEW_BUCKET=airquality-local
export AWS_PAGER=""
aws sqs create-queue --queue-name airquality-queue
aws s3 mb s3://airquality-local
aws dynamodb create-table --table-name airmax-rushildaya-aq-measurements --attribute-definitions AttributeName=composite_location,AttributeType=S AttributeName=timestamp_utc,AttributeType=N --key-schema AttributeName=composite_location,KeyType=HASH AttributeName=timestamp_utc,KeyType=RANGE --billing-mode PAY_PER_REQUEST
aws dynamodb create-table --table-name airmax-rushildaya-aq-aggregations --attribute-definitions AttributeName=composite_location,AttributeType=S AttributeName=param,AttributeType=S --key-schema AttributeName=composite_location,KeyType=HASH AttributeName=param,KeyType=RANGE --billing-mode PAY_PER_REQUEST
python make_india_data.py
python run_local.py
