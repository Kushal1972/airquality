# AirWatch North India

**Cloud-Native Real-Time Air Quality Intelligence, Historical MapReduce Analytics, and Seasonal Forecasting on AWS**  
**Course:** UCS531 — Cloud Computing  
**Region:** AWS `ap-southeast-2` (Asia Pacific – Sydney)

---

## Team & Supervision

| Name | Roll Number |
| :--- | :--- | :--- |
| **Kushal** | `1024160003` |
| **Aryan Chaturvedi** | `1024160009` |
| **Uday Singh** | `1024160031` |
| **Faculty Supervisor** | **VP Singh** |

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
