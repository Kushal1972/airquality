# AirWatch North India

**Cloud-Native Real-Time Air Quality Intelligence, Historical MapReduce Analytics, and Seasonal Forecasting on AWS**  
**Course:** UCS531 — Cloud Computing  
**Region:** AWS `ap-southeast-2` (Asia Pacific – Sydney)

---

## Team & Supervision

| **Kushal** | `1024160003` |
| **Aryan Chaturvedi** | `1024160009` |
| **Uday Singh** | `1024160031` |
| **Faculty Supervisor** | **Dr. VP Singh** |

---

## Overview

**AirWatch North India** is an end-to-end, production-deployed cloud air quality monitoring and analytics platform built on Amazon Web Services (AWS). Moving beyond monolithic polling scripts and local mock environments, the system implements a **dual-path hybrid cloud architecture**:

1. **Real-Time Event-Driven Pipeline:** Polls live particulate matter ($PM_{2.5}$ and $PM_{10}$) estimates from the **Open-Meteo / Copernicus CAMS Air Quality API** every 10 minutes across six North Indian cities (**Amritsar, Chandigarh, Delhi, Jalandhar, Ludhiana, and Patiala**), buffers readings in **Amazon SQS**, processes 3-hour rolling CPCB AQI aggregations via **AWS Lambda**, persists data in **Amazon DynamoDB**, and publishes both a static public HTML summary on **Amazon S3** and an interactive **Streamlit** dashboard on **Amazon EC2**.
2. **Offline Batch Analytics & Forecasting:** Executes a distributed **MapReduce** pipeline over the historical Kaggle *Air Quality Data in India (2015–2020)* corpus (`city_day.csv`) to quantify seasonal pollution surges and trains a per-city seasonal regression model to generate 12-month forward $PM_{2.5}$ projections with 95% confidence bands.

---

## Key Features

### 1. Live Monitor (`Tab 1`)
* **Automated 10-Minute Ingestion:** Continuously polls live Copernicus CAMS atmospheric composition estimates via Open-Meteo with UTC timestamp tracking.
* **3-Hour Rolling Window Smoothing:** Aggregates trailing measurements per city and pollutant to eliminate transient sensor noise while preserving responsiveness.
* **Official Indian CPCB AQI Engine:** Computes linear sub-indices for $PM_{2.5}$ and $PM_{10}$ against Central Pollution Control Board (CPCB) National AQI breakpoints (`Good`, `Satisfactory`, `Moderate`, `Poor`, `Very Poor`, `Severe`), identifies the dominant pollutant, and displays actionable health advisories.
* **Regional Extremes & Multi-City Grid:** Highlights the cleanest and most polluted cities in real time alongside a comparative card grid covering all six North Indian stations.

### 2. Historical Seasonal Analysis (`Tab 2`)
* **MapReduce Climatology (`2015–2020`):** Processes multi-year daily air quality records (`Mapper` $\rightarrow$ `Shuffle/Sort` $\rightarrow$ `Reducer`) into `seasonal.tsv` to extract deterministic monthly $PM_{2.5}$ baselines.
* **Winter Surge Quantification:** Computes the post-monsoon/winter amplification ratio (`Oct–Nov` mean vs. `Jul–Aug` monsoon trough) across 13 benchmark Indian cities (e.g., Delhi `4.24×`, Lucknow `4.11×`, Amritsar `2.54×`).
* **Interactive City Trend & Heatmap:** Displays per-city monthly trajectories overlaid on CPCB category bands alongside a 13-city color-coded seasonal heatmap.

### 3. 12-Month Seasonal Forecast (`Tab 3`)
* **Predictive Regression Model:** Generates forward 12-month monthly mean $PM_{2.5}$ projections (`forecast.json`) with 95% confidence intervals.
* **Comparative Benchmarking:** Compares expected monthly pollution against each city's annual baseline, ranks cities by projected severity (`#1` to `#13`), and overlays historical reference markers.

### 4. Dual Presentation Tiers & Live Architecture View (`Tab 4`)
* **Interactive EC2 Dashboard:** Multi-tab Streamlit web application hosted on Ubuntu 22.04 (`t3.micro`, TCP port `8501`).
* **Zero-Compute S3 Static Webpage:** Automatically regenerated public HTML status page hosted on Amazon S3 (`airquality-web-057101426312.s3-website.ap-southeast-2.amazonaws.com`) updated directly by AWS Lambda on every ingestion cycle.

---

## System Architecture

```text
                       [ LIVE EVENT-DRIVEN PIPELINE (ap-southeast-2) ]

  +-------------------+      +-------------------+      +---------------------+
  | Open-Meteo / CAMS | ---> |   Feed Producer   | ---> |     Amazon SQS      |
  |  Air Quality API  |      |  (10-min polling) |      | (airquality-queue)  |
  +-------------------+      +-------------------+      +----------+----------+
                                                                   |
                                                                   v
  +-------------------+      +-------------------+      +---------------------+
  |     Amazon S3     | <--- |    AWS Lambda     | <--- | Event Source Map    |
  | Static HTML Page  |      | airquality-proc.  |      |   (Batch Trigger)   |
  +-------------------+      +---------+---------+      +---------------------+
                                       |
                        +--------------+--------------+
                        |                             |
                        v                             v
          +---------------------------+   +---------------------------+
          |      Amazon DynamoDB      |   |      Amazon DynamoDB      |
          |  ...-aq-measurements      |   |  ...-aq-aggregations      |
          |    (Raw 10-min Logs)      |   | (3-Hr Rolling CPCB AQI)   |
          +---------------------------+   +-------------+-------------+
                                                        |
                                                        v
  +-------------------+      +-------------------+      +---------------------+
  |  Kaggle Dataset   | ---> |   MapReduce Job   | ---> |   Streamlit App     |
  | city_day.csv      |      | & Forecast Model  |      | Amazon EC2 (t3.micro|
  |   (2015–2020)     |      | seasonal/forecast |      |  IAM Role Auth)     |
  +-------------------+      +-------------------+      +---------------------+


# Known Issues:
* Measurement keys do not account for parameter names, the assumption being that we won't get multiple parameters for a composite_location at the same time. This assumption is not robust

* Dynamodb makes an assumption that all parameters will be available at least in the first 1000 items for a partition. This assumption is not robust

---

## Project File Structure

~/airquality/
├── streamlit_app.py         # Main 4-tab Streamlit dashboard & live AWS pipeline orchestrator
├── live_feed.py             # Polls Open-Meteo API for 6 cities & enqueues messages to Amazon SQS
├── lambda_handler.py        # AWS Lambda handler: validates, aggregates 3-hr AQI, updates DynamoDB & S3
├── aqi.py                   # CPCB AQI sub-index breakpoint calculations & health advisory mappings
├── mapreduce_seasonal.py    # Offline MapReduce job (Mapper -> Shuffle/Sort -> Reducer) for 2015–2020 data
├── forecast_build.py        # Seasonal regression model generating 12-month forecasts & 95% intervals
├── seasonal.tsv             # Pre-computed monthly PM2.5 averages generated by MapReduce
├── monthly.tsv              # Intermediate monthly historical aggregation table
├── forecast.json            # Pre-computed 12-month PM2.5 forecast output
├── requirements.txt         # Python dependencies (streamlit, boto3, pandas, altair, flask, pyyaml)
└── streamlit.log            # Runtime logs for background Streamlit server execution

---

## Deployment & Operations Guide

### 1. Start EC2, Retrieve Dynamic Public IP & Connect via SSH
aws ec2 start-instances --instance-ids i-0f6b495859cc40efe --region ap-southeast-2
aws ec2 wait instance-running --instance-ids i-0f6b495859cc40efe --region ap-southeast-2
NEW_IP=$(aws ec2 describe-instances --instance-ids i-0f6b495859cc40efe --region ap-southeast-2 --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
echo "http://$NEW_IP:8501"
aws ec2-instance-connect send-ssh-public-key --instance-id i-0f6b495859cc40efe --instance-os-user ubuntu --region ap-southeast-2 --ssh-public-key file://~/.ssh/airwatch_key.pub
ssh -o StrictHostKeyChecking=no -i ~/.ssh/airwatch_key ubuntu@$NEW_IP

### 2. Launch the Live Streamlit Server on EC2
cd ~/airquality
export AWS_REGION=ap-southeast-2
export AWS_DEFAULT_REGION=ap-southeast-2
export S3_VIEW_BUCKET=airquality-web-057101426312
pkill -f streamlit 2>/dev/null || true
nohup python3 -m streamlit run streamlit_app.py --server.port 8501 --server.address 0.0.0.0 > streamlit.log 2>&1 &
sleep 3
cat streamlit.log

### 3. Pause Compute After Use
Exit the EC2 SSH session (exit) and run in CloudShell:
aws ec2 stop-instances --instance-ids i-0f6b495859cc40efe --region ap-southeast-2
