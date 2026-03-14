

## What this project does

ABC Corporation runs 21 servers across 5 locations (Berlin, London, New York, Sydney, Tokyo). They collect performance logs — CPU usage, memory, disk IO, network traffic, uptime — and needed a way to monitor server health over time.

The pipeline takes those raw logs (200 entries, Jan–Mar 2025), validates and cleans them, computes useful derived metrics like health status and anomaly flags, and surfaces everything through a 4-page monitoring dashboard.

---

## Folder structure

```
Neo_Stats_Internship/
│
├── data/
│   ├── Sample_Data_Ingestion.csv      ← original dataset
│   ├── ingested_data.csv              ← post-ingestion backup
│   └── transformed_data.csv          ← final transformed output
│
├── scripts/
│   ├── data_ingestion.py              ← Python ETL script
│   └── transformation.sql             ← T-SQL transformation
│
├── dashboard/
│   ├── dashboard.pbix                 ← Power BI report
│            
│
├── documentation/
│   ├── ABC_Documentation.docx        ← dataset + pipeline docs
│   └── ABC_Presentation.pptx         ← project presentation
│
└── README.md
```

---

## How to run it

You'll need Python 3, MS SQL Server with ODBC Driver 17, and Power BI Desktop.

**1. Set up the database**

Create a database called `Neo_DB` in SQL Server Management Studio. The ingestion script will create the table automatically.

**2. Update the connection string**

Open `scripts/data_ingestion.py` and change the server name to match yours:

```python
SQL_SERVER_NAME = "BISHALPC"
SQL_DATABASE    = "Neo_DB"
```

The script uses Windows Authentication so no password needed.

**3. Run the ingestion script**

```bash
pip install pandas pyodbc
python scripts/data_ingestion.py
```

This loads the CSV, runs validation checks, masks PII fields with SHA-256, and inserts 200 rows into `raw_server_logs`.

**4. Run the SQL transformation**

Open SSMS, connect to Neo_DB, open `scripts/transformation.sql` and run it. This creates the `transformed_server_logs` table with all derived columns.

**5. Open the dashboard**

Open `dashboard/dashboard.pbix` in Power BI Desktop. It connects to Neo_DB via import. If prompted, update the server name to match yours.

---

## The pipeline

```
Sample_Data_Ingestion.csv
        ↓
data_ingestion.py
  - schema validation (18 columns)
  - null + range checks
  - SHA-256 hashing of PII fields
  - inserts into raw_server_logs
        ↓
transformation.sql
  - computes Availability_Pct
  - computes Resource_Pressure_Score (weighted)
  - classifies Health_Status (4 tiers)
  - flags anomalies (Is_Anomaly)
  - outputs transformed_server_logs
        ↓
Power BI Dashboard
  - Calendar table via CALENDARAUTO()
  - 11 DAX measures
  - 4-page dark theme report
```

---

## Dashboard pages

| Page | What it shows |
|------|---------------|
| Executive Overview | Fleet-wide KPIs — CPU, memory, availability, anomaly rate, critical server % |
| Server Health Monitor | Per-server health table, anomaly detection, health trends by month |
| Resource Utilization | CPU and memory trend lines, scatter plot, disk IO, CPU by hour of day |
| Network & Availability | Uptime %, gauge chart, network traffic trends, reliability scores, downtime |

All four pages have interactive slicers for Month, Location, OS Type, Health Status, and Instance Size.

---

## Key things I built

**Weighted Resource Pressure Score**
Instead of averaging CPU, memory, and disk equally, I weighted them based on their real-world impact: CPU at 40%, memory at 35%, disk IO at 25%. This gives a single number that reflects how stressed a server actually is.

**4-tier health classification**
Healthy / Warning / Critical / Degraded — each with distinct colour coding throughout the dashboard. Made it much easier to triage at a glance rather than trying to read raw percentages.

**PII masking**
Admin names, email addresses, phone numbers, and IP addresses are all hashed with SHA-256 before hitting the database. The originals never get stored.

**Calendar table**
Built in DAX using CALENDARAUTO() so time filtering works properly across all visuals. Removing the date hierarchy from trend chart axes was one of those things that took a while to figure out but made a big difference to how the charts look.

---

## Tech stack

- **Python 3** — pandas, pyodbc, hashlib
- **MS SQL Server** — ODBC Driver 17, Windows Authentication
- **T-SQL** — run in SSMS against Neo_DB
- **Power BI Desktop** — DAX, DirectQuery, dark theme

---

## A note on Azure

The assignment brief specified Azure Data Lake Storage or Azure SQL Database. I implemented the equivalent pipeline locally using MS SQL Server due to environment constraints during the internship. The scripts, SQL, and Power BI model are all infrastructure-independent — migrating to Azure would just mean updating the connection string in `data_ingestion.py` to point to an Azure SQL Database endpoint.

The full local-to-Azure component mapping is documented in `documentation/ABC_Documentation.docx`.

---

## Dataset

- **Source:** Sample_Data_Ingestion.csv
- **Records:** 200 log entries
- **Servers:** 21 unique hostnames
- **Locations:** Berlin Germany, London UK, New York USA, Sydney Australia, Tokyo Japan
- **Period:** January 15 – March 15, 2025
- **Health breakdown:** 65 Healthy · 62 Warning · 50 Critical · 23 Degraded
- **Anomalies:** 6 flagged entries (3.0% of total)
