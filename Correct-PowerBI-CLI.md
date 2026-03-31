# Correct Power BI CLI — Complete Field Guide (New Approach)
### From Zero to a Fully-Built Report via the Fabric REST API — No .pbix Surgery
### Works for ANY dataset, ANY report layout

> **Date completed:** 2026-03-31
> **Environment:** Windows 10 Pro, Git Bash + CMD, Node.js v24, Python 3.10, Power BI Pro
> **Dataset used:** NVDA.csv — 474,494 rows of NVIDIA minute-level OHLCV stock data (2021–2026)
> **End result:** 3-page interactive Power BI report with 9 visuals, deployed via Fabric REST API with zero .pbix surgery
> **Total scripts:** 3 Python files + 1 config file + 1 static JSON file

---

## Why This Guide Exists — The Old Way Was Broken

The previous approach (documented in `PowerBI-CLI.md`) worked, but it was fragile:

- It downloaded a `sample.pbix` from Microsoft as a "structural donor"
- It cracked open the ZIP, replaced internal files, kept the binary DataModel
- It required UTF-16 LE encoding without BOM for specific files — one wrong encode causes `RequestedFileIsEncryptedOrCorrupted`
- It used the legacy `/imports` endpoint which requires a full binary `.pbix` blob
- Microsoft can change the `.pbix` package format at any time and silently break everything

**This guide uses the correct 2025-2026 approach:**
- Report definition = plain UTF-8 JSON files (no ZIP, no binary, no encoding tricks)
- Deployment = Fabric REST API v1 (`api.fabric.microsoft.com`)
- Data = Power BI Push Dataset API (same as before — this part was always fine)
- Result = a live, updatable Power BI report that you maintain as code

---

## Table of Contents
1. [What You Need Before Starting](#1-what-you-need-before-starting)
2. [Installing Everything](#2-installing-everything)
3. [Logging In — Two Different Auth Systems](#3-logging-in--two-different-auth-systems)
4. [Creating a Power BI Workspace](#4-creating-a-power-bi-workspace)
5. [Understanding the Two APIs](#5-understanding-the-two-apis)
6. [Project Folder Structure](#6-project-folder-structure)
7. [Preparing Your CSV Data](#7-preparing-your-csv-data)
8. [config.py — Central Configuration](#8-configpy--central-configuration)
9. [push_data.py — Pushing Data to Power BI](#9-push_datapy--pushing-data-to-power-bi)
10. [The Report Layout System — How Visuals Work](#10-the-report-layout-system--how-visuals-work)
11. [The PBIR Format — What Replaced .pbix](#11-the-pbir-format--what-replaced-pbix)
12. [deploy_report.py — The Complete Script](#12-deploy_reportpy--the-complete-script)
13. [Running Everything End-to-End](#13-running-everything-end-to-end)
14. [Errors Encountered and How They Were Solved](#14-errors-encountered-and-how-they-were-solved)
15. [Adapting This to Any Dataset](#15-adapting-this-to-any-dataset)
16. [Updating an Existing Report](#16-updating-an-existing-report)
17. [Full File Listing and Key IDs](#17-full-file-listing-and-key-ids)
18. [API Quick Reference](#18-api-quick-reference)

---

## 1. What You Need Before Starting

### Accounts
- A **Microsoft account** (personal @outlook.com or work/school account)
- A **Power BI Pro** license OR a **Microsoft Fabric Free Trial** license
  - To check: go to https://app.powerbi.com and sign in. If you can create workspaces, you have enough license.

### Knowledge assumed
- You can open a terminal / command prompt
- You know how to run a Python or Node.js script
- You know what a CSV file is

### Things this guide will install for you (step by step)
- Node.js (for npm)
- Python 3
- Power BI CLI (`pbicli`) via npm
- Azure CLI (`az`) — the single most important tool
- Python libraries: `requests`

---

## 2. Installing Everything

Run every command below **one at a time** and confirm each one works before moving to the next.

### 2.1 Check if Node.js is installed

```bash
node --version
```

Expected output: `v14.0.0` or higher (we used `v24.13.0`).
If not installed: download from https://nodejs.org → choose "LTS" → install → restart terminal.

### 2.2 Check if npm is installed

```bash
npm --version
```

Expected output: `6.0.0` or higher. npm comes with Node.js automatically.

### 2.3 Check if Python is installed

```bash
py -3 --version
# or on Mac/Linux:
python3 --version
```

Expected output: `Python 3.8.0` or higher (we used `3.10.6`).
If not installed: download from https://python.org → "Downloads" → check "Add Python to PATH" during install.

### 2.4 Install the Power BI CLI (pbicli)

> **CRITICAL — MUST open terminal as Administrator on Windows**
> If you don't, you will get: `EPERM: operation not permitted, mkdir 'C:\Program Files\nodejs\node_modules\'`

Open terminal as Administrator:
- Press Windows key → type "cmd" → right-click "Command Prompt" → "Run as administrator"

Then run:
```bash
npm install -g @powerbi-cli/powerbi-cli
```

This installs `pbicli` version 1.3.3 (or newer). It is the **community-maintained** Power BI CLI.

> **Common mistake — wrong package names:**
> | Package | Status |
> |---|---|
> | `@powerbi-cli/powerbi-cli` | CORRECT — this is the one |
> | `powerbi-cli` | WRONG — old 2017 SDK, unrelated |
> | `@powerbi-tools/cli` | WRONG — does not exist (404) |

Verify installation:
```bash
pbicli --help
```
You should see ASCII art and a list of command groups.

### 2.5 Install Azure CLI

This is required for the new approach. The Fabric REST API needs a specific token that only Azure CLI can provide cleanly.

Download and install:
- Go to: https://aka.ms/installazurecliwindows
- Download the `.msi` installer
- Run it, click through the installer
- Restart your terminal after installation

Verify:
```bash
az --version
```
Expected: `azure-cli 2.x.x` and a list of extensions.

### 2.6 Install Python libraries

In a **normal** terminal (not admin required):
```bash
pip install requests
```

That is the only Python library this project needs. `requests` is for making HTTP calls to the Power BI and Fabric APIs.

Verify:
```bash
py -3 -c "import requests; print('requests OK', requests.__version__)"
```

---

## 3. Logging In — Two Different Auth Systems

This is the most important section. The new approach uses **two separate authentication systems** for two different APIs. You must be logged into both.

### Why two logins?

| API | URL | Auth token needed |
|---|---|---|
| Power BI REST API | `api.powerbi.com` | Power BI token (from `pbicli login`) |
| Fabric REST API | `api.fabric.microsoft.com` | Fabric token (from `az login`) |

These are different Microsoft services with different OAuth audiences. A token for one **will not work** on the other. This was discovered when the script returned `401 Unauthorized` when trying to use the pbicli token with the Fabric API.

### 3.1 Login to pbicli (Power BI)

```bash
pbicli login
```

A browser window opens. Sign in with your Microsoft account. After signing in, the terminal shows `Logged in`.

The token is stored at:
```
C:\Users\YOUR_USERNAME\.powerbi-cli\accessTokens.json
```

This token is used by `push_data.py` to create the push dataset and push rows.

Verify:
```bash
pbicli workspace list
```
Returns `[]` if you have no workspaces — that means login worked. An error means login failed.

### 3.2 Login to Azure CLI (Fabric)

Since we are working from a terminal (SSH or local), use the device code flow. This shows a code in the terminal and you finish login in a browser on any device.

```bash
az login --use-device-code
```

The terminal shows:
```
To sign in, use a web browser to open the page https://microsoft.com/devicelogin
and enter the code XXXXXXXX to authenticate.
```

Open that URL in any browser, enter the code, sign in with the same Microsoft account.

The terminal then shows your account info:
```json
{
  "name": "N/A(tenant level account)",
  "user": { "name": "your@email.com", "type": "user" }
}
```

This token is used by `deploy_report.py` to create and update reports via the Fabric API.

Verify that the Fabric token works:
```bash
az account get-access-token --resource https://api.fabric.microsoft.com --query accessToken -o tsv
```
You should see a long string starting with `eyJ...`. That is the JWT token.

> **Token expiry:** Both tokens expire. If a script returns 401 after working before, run `pbicli login` and/or `az login --use-device-code` again.

---

## 4. Creating a Power BI Workspace

A workspace is like a folder in Power BI where your datasets and reports live.

```bash
pbicli workspace create --workspace "MyProjectName"
```

> **Common mistake:** The flag is `--workspace`, NOT `--name`.
> `pbicli workspace create --name "test"` gives: `error: unknown option '--name'`

Output:
```json
{
  "isReadOnly": false,
  "isOnDedicatedCapacity": false,
  "id": "03be80ba-1c4e-4b78-ab77-7943b95bf6eb",
  "name": "MyProjectName"
}
```

**Save the `id` field.** This is your `WORKSPACE_ID`. It goes into `config.py` and is used in every API call.

Verify the workspace exists:
```bash
pbicli workspace list
```

---

## 5. Understanding the Two APIs

Before writing any code, understand which API does what.

### 5.1 Power BI REST API (legacy — still used for data)

```
Base URL: https://api.powerbi.com/v1.0/myorg
Auth token from: pbicli login
```

Used for:
- Creating push datasets: `POST /groups/{wid}/datasets`
- Pushing rows of data: `POST /groups/{wid}/datasets/{did}/tables/{tbl}/rows`
- Clearing rows: `DELETE /groups/{wid}/datasets/{did}/tables/{tbl}/rows`

This API has no endpoint for creating reports from a definition. That is why the old approach had to use `.pbix` binary imports.

### 5.2 Fabric REST API (new — used for reports)

```
Base URL: https://api.fabric.microsoft.com/v1
Auth token from: az login
```

Used for:
- Listing items in workspace: `GET /workspaces/{wid}/items?type=Report`
- Creating a report from a definition: `POST /workspaces/{wid}/reports`
- Updating a report definition: `POST /workspaces/{wid}/reports/{rid}/updateDefinition`
- Polling async operations: `GET /operations/{operationId}`

This API accepts report definitions as plain JSON files encoded in base64. No binary, no ZIP.

> **Important:** The Fabric API sometimes returns `202 Accepted` instead of `200 OK`. This means the operation is running asynchronously. Your code must poll the operation URL until the status becomes `Succeeded` or `Failed`. The deploy script handles this automatically.

---

## 6. Project Folder Structure

Create this folder structure. You can name the top folder anything.

```
MyProject/
├── NVDA.csv                  ← your source data file
├── config.py                 ← all IDs and names — edit this first
├── push_data.py              ← Step 1: push/refresh data
├── deploy_report.py          ← Step 2: build report and deploy
└── report/
    ├── .platform             ← static Fabric metadata (create once, never change)
    ├── definition.pbir       ← generated by deploy_report.py (dataset binding)
    └── report.json           ← generated by deploy_report.py (full layout)
```

The `report/` folder is where the generated PBIR definition files are saved. After running the deploy script, you can open these files in any text editor to see exactly what was sent to Power BI.

---

## 7. Preparing Your CSV Data

### What the CSV must look like

The CSV must have a header row. Column names can be anything — you will map them in `push_data.py`.

Example (NVDA stock data):
```
datetime,open,high,low,close,volume
2021-03-09 13:52:00+00:00,535.16,536.47,534.51,535.81,12345
2021-03-09 13:53:00+00:00,535.81,537.10,535.50,536.90,11200
...
```

### Aggregation strategy

If your CSV has many rows (minute-level, hourly, transaction-level), you should **aggregate to daily or weekly** before pushing to Power BI. Reasons:
- Power BI push dataset limit: 1,000,000 rows per day, 200,000 rows total stored
- Fewer rows = faster report rendering
- Daily data is almost always more useful for charts

For NVDA: 474,494 minute-level rows → aggregated to 1,254 daily rows.

### Derived columns you can add

During aggregation, you can compute extra columns that make your report richer:

```python
# For stock data:
price_change     = today_close - yesterday_close
price_change_pct = (today_close - yesterday_close) / yesterday_close * 100
daily_range      = today_high - today_low

# For sales data you might add:
revenue          = quantity * unit_price
margin_pct       = (revenue - cost) / revenue * 100

# For web analytics:
bounce_rate_delta = today_bounce_rate - yesterday_bounce_rate
```

---

## 8. config.py — Central Configuration

Create this file first. It is the single place you change IDs and names when adapting to a new project.

```python
# config.py
import os

# ── Power BI workspace ─────────────────────────────────────────────────────────
WORKSPACE_ID = 'YOUR_WORKSPACE_ID_HERE'
# Get this from: pbicli workspace create --workspace "name"  (the "id" field)

# ── Push dataset ───────────────────────────────────────────────────────────────
# After running push_data.py, paste the Dataset ID here.
# Set to None on first run — push_data.py will create the dataset and print the ID.
DATASET_ID = None

# ── Names ──────────────────────────────────────────────────────────────────────
DATASET_NAME = 'My Dataset Name'
TABLE_NAME   = 'MyTableName'      # no spaces, no special characters
REPORT_NAME  = 'My Report Name'

# ── Local paths ────────────────────────────────────────────────────────────────
HERE     = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, 'your_data.csv')

# ── API base URLs — do NOT change these ───────────────────────────────────────
PBI_API    = 'https://api.powerbi.com/v1.0/myorg'
FABRIC_API = 'https://api.fabric.microsoft.com/v1'
```

For the NVDA project specifically:
```python
WORKSPACE_ID = '03be80ba-1c4e-4b78-ab77-7943b95bf6eb'
DATASET_ID   = '8939c304-3201-4325-9c05-26eb53e519af'
DATASET_NAME = 'NVDA Stock Data'
TABLE_NAME   = 'NVDA_Daily'
REPORT_NAME  = 'NVDA Analysis (New Approach)'
```

---

## 9. push_data.py — Pushing Data to Power BI

### Full annotated script

```python
"""
push_data.py — Step 1
Reads your CSV, aggregates to daily, pushes to a Power BI push dataset.
Run: py -3 push_data.py
"""

import json, os, sys, csv
import requests
from config import WORKSPACE_ID, DATASET_ID, DATASET_NAME, TABLE_NAME, CSV_PATH, PBI_API

# ── Auth: read token from pbicli ──────────────────────────────────────────────
TOKEN_FILE = os.path.join(os.path.expanduser('~'), '.powerbi-cli', 'accessTokens.json')
try:
    TOKEN = json.load(open(TOKEN_FILE))['powerbi']['accessToken']
except FileNotFoundError:
    print("ERROR: Not logged in. Run:  pbicli login")
    sys.exit(1)

HEADERS = {'Authorization': f'Bearer {TOKEN}', 'Content-Type': 'application/json'}

# ── Read + aggregate CSV to daily ──────────────────────────────────────────────
print(f"Reading {CSV_PATH} ...")
daily_map = {}
with open(CSV_PATH, newline='', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    for row in reader:
        # ADAPT THIS: change 'datetime' to your date column name
        date = row['datetime'].split(' ')[0]   # "2021-03-09 13:52:00" → "2021-03-09"
        
        o = float(row['open'])
        h = float(row['high'])
        l = float(row['low'])
        c = float(row['close'])
        v = int(row['volume'])
        
        if date not in daily_map:
            daily_map[date] = {
                'date': date, 'open': o, 'high': h,
                'low': l, 'close': c, 'volume': v
            }
        else:
            d = daily_map[date]
            d['high']   = max(d['high'], h)    # highest high of the day
            d['low']    = min(d['low'],  l)    # lowest low of the day
            d['close']  = c                    # last close of the day
            d['volume'] += v                   # sum of all volume

daily = sorted(daily_map.values(), key=lambda x: x['date'])
print(f"  Aggregated: {len(daily)} trading days")

# ── Add derived columns ───────────────────────────────────────────────────────
rows = []
for i, d in enumerate(daily):
    prev = daily[i - 1] if i > 0 else None
    rows.append({
        'date':             d['date'] + 'T00:00:00Z',  # must be ISO 8601 for DateTime type
        'open':             round(d['open'],  4),
        'high':             round(d['high'],  4),
        'low':              round(d['low'],   4),
        'close':            round(d['close'], 4),
        'volume':           d['volume'],
        'price_change':     round(d['close'] - prev['close'], 4) if prev else 0,
        'price_change_pct': round((d['close'] - prev['close']) / prev['close'] * 100, 4) if prev else 0,
        'daily_range':      round(d['high'] - d['low'], 4),
    })

# ── Create dataset (first time) or reuse existing ─────────────────────────────
dataset_id = DATASET_ID

if not dataset_id:
    print(f"\nCreating push dataset '{DATASET_NAME}' ...")
    schema = {
        'name': DATASET_NAME,
        'defaultMode': 'Push',     # MUST be "Push" not "Streaming"
        'tables': [{
            'name': TABLE_NAME,
            'columns': [
                # ADAPT THIS: list every column you're pushing with its data type
                # Valid types: DateTime, Double, Int64, Boolean, String
                {'name': 'date',             'dataType': 'DateTime'},
                {'name': 'open',             'dataType': 'Double'},
                {'name': 'high',             'dataType': 'Double'},
                {'name': 'low',              'dataType': 'Double'},
                {'name': 'close',            'dataType': 'Double'},
                {'name': 'volume',           'dataType': 'Int64'},
                {'name': 'price_change',     'dataType': 'Double'},
                {'name': 'price_change_pct', 'dataType': 'Double'},
                {'name': 'daily_range',      'dataType': 'Double'},
            ],
        }],
    }
    r = requests.post(
        f"{PBI_API}/groups/{WORKSPACE_ID}/datasets",
        headers=HEADERS, json=schema
    )
    if r.status_code not in (200, 201):
        print(f"FAILED ({r.status_code}): {r.text}")
        sys.exit(1)
    dataset_id = r.json()['id']
    print(f"  Dataset created: {dataset_id}")
    print(f"\n  >>> IMPORTANT: Paste this into config.py:  DATASET_ID = '{dataset_id}'  <<<\n")
else:
    # Clear old rows before pushing fresh data
    print(f"\nReusing dataset {dataset_id}. Clearing old rows ...")
    r = requests.delete(
        f"{PBI_API}/groups/{WORKSPACE_ID}/datasets/{dataset_id}/tables/{TABLE_NAME}/rows",
        headers=HEADERS
    )
    print(f"  Cleared: HTTP {r.status_code}")

# ── Push rows in batches of 1000 ──────────────────────────────────────────────
# Power BI limit: 10,000 rows per POST. We use 1,000 to be safe.
print(f"Pushing {len(rows)} rows ...")
BATCH = 1000
for i in range(0, len(rows), BATCH):
    r = requests.post(
        f"{PBI_API}/groups/{WORKSPACE_ID}/datasets/{dataset_id}/tables/{TABLE_NAME}/rows",
        headers=HEADERS,
        json={'rows': rows[i:i + BATCH]}
    )
    if r.status_code not in (200, 201):
        print(f"\nFAILED at row {i}: ({r.status_code}): {r.text[:300]}")
        sys.exit(1)
    print(f"\r  Pushed {min(i + BATCH, len(rows))}/{len(rows)}", end='', flush=True)

print(f"\n\nData push complete. Dataset ID: {dataset_id}")
print("Next: add DATASET_ID to config.py, then run:  py -3 deploy_report.py")
```

### Run it:
```bash
py -3 push_data.py
```

### What to do with the output:
If `DATASET_ID = None` in config.py, the script will print something like:
```
Dataset created: 8939c304-3201-4325-9c05-26eb53e519af

>>> IMPORTANT: Paste this into config.py: DATASET_ID = '8939c304-3201-4325-9c05-26eb53e519af' <<<
```

Open `config.py` and set that ID. Never run with `DATASET_ID = None` twice or you will create duplicate datasets.

---

## 10. The Report Layout System — How Visuals Work

Before writing `deploy_report.py`, you need to understand how Power BI visuals are defined in JSON. This is the core of what makes a report.

### 10.1 The building blocks

Every visual on a report page needs three things:
1. **Position and size** — where on the canvas, how big
2. **prototypeQuery** — what data to load (which table, which columns, what aggregation)
3. **projections** — how to map query results to visual axes

### 10.2 The canvas coordinate system

Power BI reports use a canvas that is **1280 × 720 pixels** by default (widescreen).

```
(0,0)───────────────────────────────(1280,0)
  │                                      │
  │         Report Canvas                │
  │                                      │
(0,720)─────────────────────────────(1280,720)
```

Positions are: `x` = distance from left, `y` = distance from top, `width`, `height`.

Example — two charts stacked vertically, each full width:
```python
# Top chart: x=0, y=0, width=1280, height=340
# Bottom chart: x=0, y=340, width=1280, height=380
# Together they fill the 1280x720 canvas (340 + 380 = 720)
```

Example — four cards side by side across the top:
```python
CW = 1280 // 4  # = 320 pixels each
# Card 1: x=0,    y=0, width=320, height=200
# Card 2: x=320,  y=0, width=320, height=200
# Card 3: x=640,  y=0, width=320, height=200
# Card 4: x=960,  y=0, width=320, height=200
```

### 10.3 The prototypeQuery — how data binding works

This is the JSON structure that tells Power BI "load data from this table, give me these columns, apply this aggregation".

For a **line chart with date on X axis and close price on Y axis:**
```json
{
  "Version": 2,
  "From": [
    {"Name": "n", "Entity": "NVDA_Daily", "Type": 0}
  ],
  "Select": [
    {
      "Column": {
        "Expression": {"SourceRef": {"Source": "n"}},
        "Property": "date"
      },
      "Name": "NVDA_Daily.date"
    },
    {
      "Aggregation": {
        "Expression": {
          "Column": {
            "Expression": {"SourceRef": {"Source": "n"}},
            "Property": "close"
          }
        },
        "Function": 0
      },
      "Name": "Sum(NVDA_Daily.close)"
    }
  ],
  "OrderBy": [
    {
      "Direction": 1,
      "Expression": {
        "Column": {
          "Expression": {"SourceRef": {"Source": "n"}},
          "Property": "date"
        }
      }
    }
  ]
}
```

Breaking it down:
- `From` — declares the table alias: `"n"` refers to `"NVDA_Daily"`
- `Select` — two items: the X column and the Y aggregation
- The raw column (`date`) has `Name = "NVDA_Daily.date"` — pattern: `TABLE.COLUMN`
- The aggregated column (`close`) has `Name = "Sum(NVDA_Daily.close)"` — pattern: `FunctionName(TABLE.COLUMN)`
- `OrderBy` — sort by the X column ascending (Direction 1 = ascending)

### 10.4 Aggregation function codes

| Code | Function | When to use |
|---|---|---|
| `0` | Sum | Revenue, volume, total count |
| `1` | Average | Average price, average rating |
| `2` | Min | Lowest price, earliest date |
| `3` | Max | Highest price, peak value |
| `4` | Count | Number of records |

### 10.5 Visual types and their projection keys

The `projections` in the visual config must use the correct key names for each visual type:

| visualType | X axis key | Y axis key | Notes |
|---|---|---|---|
| `lineChart` | `Category` | `Y` | Line chart — best for time series |
| `columnChart` | `Category` | `Y` | Vertical bar chart |
| `barChart` | `Category` | `Y` | Horizontal bar chart |
| `areaChart` | `Category` | `Y` | Filled area under line |
| `card` | (none) | `Values` | Single KPI number |
| `pieChart` | `Category` | `Y` | Pie chart |
| `scatterChart` | `X` | `Y` | Scatter plot (needs Details too) |
| `tableEx` | (none) | `Values` | Table grid |

### 10.6 The queryRef naming rule — CRITICAL

The `queryRef` values in `projections` must **exactly match** the `Name` field in the corresponding `Select` entry.

```
Select entry Name:                      matching queryRef:
─────────────────────────────────────────────────────────────
"NVDA_Daily.date"              →   "NVDA_Daily.date"
"Sum(NVDA_Daily.close)"        →   "Sum(NVDA_Daily.close)"
"Max(NVDA_Daily.high)"         →   "Max(NVDA_Daily.high)"
"Avg(NVDA_Daily.price_change_pct)" → "Avg(NVDA_Daily.price_change_pct)"
```

Pattern for raw columns:    `TABLE_NAME.COLUMN_NAME`
Pattern for aggregations:   `FunctionName(TABLE_NAME.COLUMN_NAME)`

If these don't match exactly, the visual renders empty (no error — just blank).

### 10.7 Python helper functions for building queries

Instead of writing that verbose JSON by hand for every visual, use these helpers:

```python
T = 'NVDA_Daily'   # your table name from config

# Shortcuts for building query JSON
SRC    = lambda:       {"SourceRef": {"Source": "n"}}
COL    = lambda p:     {"Column": {"Expression": SRC(), "Property": p}}
AGG    = lambda p, fn: {"Aggregation": {"Expression": COL(p), "Function": fn}}

AGGNAMES = ['Sum', 'Avg', 'Min', 'Max']
qname  = lambda p:     f"{T}.{p}"                         # "NVDA_Daily.date"
qaname = lambda p, fn: f"{AGGNAMES[fn]}({T}.{p})"        # "Sum(NVDA_Daily.close)"
```

With these, building the prototypeQuery for an XY chart becomes:
```python
def proto_xy(x_col, y_col, y_fn):
    return {
        "Version": 2,
        "From": [{"Name": "n", "Entity": T, "Type": 0}],
        "Select": [
            {**COL(x_col), "Name": qname(x_col)},
            {**AGG(y_col, y_fn), "Name": qaname(y_col, y_fn)},
        ],
        "OrderBy": [{"Direction": 1, "Expression": COL(x_col)}]
    }

# Usage:
proto = proto_xy("date", "close", 0)  # date on X, Sum(close) on Y
```

---

## 11. The PBIR Format — What Replaced .pbix

### What PBIR is

PBIR stands for Power BI Enhanced Report Format. Instead of one binary `.pbix` file, a report is represented as a folder of plain JSON files. Each file can be read, edited, and committed to Git.

For this guide we use **PBIR-Legacy**, which is the transition format: it uses a single `report.json` file for the layout (same structure as the old `Report/Layout` inside `.pbix`) but deploys via the new Fabric REST API. This is the practical choice for 2026 because:
- It uses the same layout JSON structure we already understand
- It works with Power BI Pro (no Fabric capacity required)
- It can be deployed and updated via API without any binary files

### The three files in a PBIR-Legacy deployment

**File 1: `definition.pbir`** — tells Power BI which dataset this report reads from

```json
{
  "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
  "version": "4.0",
  "datasetReference": {
    "byConnection": {
      "connectionString": "semanticmodelid=YOUR_DATASET_ID_HERE"
    }
  }
}
```

Replace `YOUR_DATASET_ID_HERE` with your `DATASET_ID` from config.py.

> **CRITICAL:** The `connectionString` must use `"byConnection"` with `"semanticmodelid=..."`. Do NOT use `"byPath"` — that only works locally in Power BI Desktop, not via REST API.

**File 2: `report.json`** — the entire report layout: pages, visuals, queries, formatting

This is generated by `deploy_report.py`. It is the same JSON structure as the old `Report/Layout` file inside `.pbix`, but now:
- Plain UTF-8 encoding (not UTF-16 LE)
- Saved as a normal `.json` file (not inside a ZIP)
- Sent via the API as base64 (not as a binary blob)

**File 3: `.platform`** — Fabric item metadata

```json
{
  "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
  "metadata": {
    "type": "Report",
    "displayName": "Your Report Name"
  },
  "config": {
    "version": "2.0",
    "logicalId": "f2a9c3d1-7e4b-4f85-9c12-8b3a5e6d1f07"
  }
}
```

The `logicalId` is a UUID that Fabric uses to identify this report item. Generate one once with:
```python
import uuid; print(uuid.uuid4())
```
Keep it fixed after that — it is the stable identity of your report.

### How the Fabric API receives these files

All three files are base64-encoded and sent as a `parts` array:

```json
{
  "displayName": "My Report",
  "definition": {
    "parts": [
      {
        "path": "definition.pbir",
        "payload": "eyIkc2NoZW1hIjogImh0dH...",
        "payloadType": "InlineBase64"
      },
      {
        "path": "report.json",
        "payload": "eyJpZCI6IDUyMzQ1Njc4OT...",
        "payloadType": "InlineBase64"
      },
      {
        "path": ".platform",
        "payload": "eyIkc2NoZW1hIjogImh0dH...",
        "payloadType": "InlineBase64"
      }
    ]
  }
}
```

Base64 encoding in Python:
```python
import base64

def b64(file_path):
    with open(file_path, 'rb') as f:
        return base64.b64encode(f.read()).decode('ascii')
```

---

## 12. deploy_report.py — The Complete Script

```python
"""
deploy_report.py — Step 2
Builds PBIR report definition and deploys via Fabric REST API.
No .pbix, no ZIP, no binary DataModel, no UTF-16 encoding.
Run: py -3 deploy_report.py
"""

import base64, json, os, sys, uuid, random, time, subprocess
import requests
from config import (
    WORKSPACE_ID, DATASET_ID, TABLE_NAME, REPORT_NAME,
    FABRIC_API, HERE
)

REPORT_DIR = os.path.join(HERE, 'report')

# ══════════════════════════════════════════════════════════════════════════════
# SECTION 1 — AUTH
# Gets a Fabric API token. Tries Azure CLI first, falls back to pbicli token.
# ══════════════════════════════════════════════════════════════════════════════

def get_token():
    # Try Azure CLI with multiple possible install paths on Windows
    az_candidates = [
        'az',
        r'C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd',
        r'C:\Program Files (x86)\Microsoft SDKs\Azure\CLI2\wbin\az.cmd',
    ]
    for az_cmd in az_candidates:
        try:
            r = subprocess.run(
                [az_cmd, 'account', 'get-access-token',
                 '--resource', 'https://api.fabric.microsoft.com'],
                capture_output=True, text=True, timeout=15, shell=True
            )
            if r.returncode == 0 and r.stdout.strip():
                token = json.loads(r.stdout)['accessToken']
                print("Auth: Azure CLI (Fabric scope) [correct]")
                return token
        except Exception:
            continue

    # Fallback: pbicli token (works for Power BI API, may fail for Fabric API)
    token_path = os.path.join(os.path.expanduser('~'), '.powerbi-cli', 'accessTokens.json')
    try:
        token = json.load(open(token_path))['powerbi']['accessToken']
        print("Auth: pbicli token [fallback — may get 401]")
        print("      If 401: run  az login --use-device-code  then retry")
        return token
    except Exception:
        pass

    print("ERROR: No auth token. Run: az login --use-device-code")
    sys.exit(1)

TOKEN   = get_token()
HEADERS = {'Authorization': f'Bearer {TOKEN}', 'Content-Type': 'application/json'}

# ══════════════════════════════════════════════════════════════════════════════
# SECTION 2 — QUERY HELPERS
# These functions build the prototypeQuery JSON for each visual.
# ══════════════════════════════════════════════════════════════════════════════

T = TABLE_NAME

SRC    = lambda:       {"SourceRef": {"Source": "n"}}
COL    = lambda p:     {"Column": {"Expression": SRC(), "Property": p}}
AGG    = lambda p, fn: {"Aggregation": {"Expression": COL(p), "Function": fn}}

AGGNAMES = ['Sum', 'Avg', 'Min', 'Max']
qname  = lambda p:     f"{T}.{p}"
qaname = lambda p, fn: f"{AGGNAMES[fn]}({T}.{p})"

def proto_xy(x_col, y_col, y_fn):
    return {
        "Version": 2,
        "From": [{"Name": "n", "Entity": T, "Type": 0}],
        "Select": [
            {**COL(x_col), "Name": qname(x_col)},
            {**AGG(y_col, y_fn), "Name": qaname(y_col, y_fn)},
        ],
        "OrderBy": [{"Direction": 1, "Expression": COL(x_col)}]
    }

def proto_card(col, fn):
    return {
        "Version": 2,
        "From": [{"Name": "n", "Entity": T, "Type": 0}],
        "Select": [{**AGG(col, fn), "Name": qaname(col, fn)}],
    }

def make_query(proto, is_card=False):
    binding = {
        "Primary": {"Groupings": [{"Projections": [0] if is_card else [0, 1]}]},
        "DataReduction": {
            "DataVolume": 3 if is_card else 4,
            "Primary": {"Top": {}} if is_card else {"Window": {"Count": 1000}}
        },
        "Version": 1
    }
    return json.dumps({"Commands": [{"SemanticQueryDataShapeCommand": {
        "Query": proto, "Binding": binding, "ExecutionMetricsKind": 1
    }}]})

# ══════════════════════════════════════════════════════════════════════════════
# SECTION 3 — VISUAL BUILDERS
# xy_vc: any chart with X and Y axes (line, column, bar, area)
# card_vc: single KPI number
# ══════════════════════════════════════════════════════════════════════════════

_z = 0
def next_z():
    global _z; _z += 1000; return _z

def title_obj(text):
    return {"title": [{"properties": {
        "show":     {"expr": {"Literal": {"Value": "true"}}},
        "text":     {"expr": {"Literal": {"Value": f"'{text}'"}}},
        "fontSize": {"expr": {"Literal": {"Value": "'12'"}}},
    }}]}

def xy_vc(x, y, w, h, vtype, x_col, y_col, y_fn, title):
    """
    Creates a visual container for any XY chart.
    x, y         = position on canvas (pixels)
    w, h         = width and height (pixels)
    vtype        = "lineChart", "columnChart", "barChart", "areaChart"
    x_col        = column name for X axis (e.g. "date")
    y_col        = column name for Y axis (e.g. "close")
    y_fn         = aggregation: 0=Sum, 1=Avg, 2=Min, 3=Max
    title        = chart title shown to user
    """
    proto = proto_xy(x_col, y_col, y_fn)
    z = next_z()
    cfg = {
        "name": uuid.uuid4().hex[:20],
        "layouts": [{"id": 0, "position": {
            "x": x, "y": y, "z": z, "tabOrder": z, "height": h, "width": w
        }}],
        "singleVisual": {
            "visualType": vtype,
            "projections": {
                "Category": [{"queryRef": qname(x_col), "active": True}],
                "Y":        [{"queryRef": qaname(y_col, y_fn)}],
            },
            "prototypeQuery": proto,
            "vcObjects": title_obj(title),
            "objects": {}
        }
    }
    return {
        "id":             random.randint(10**8, 2*10**9),
        "x": x, "y": y, "z": z, "width": w, "height": h,
        "config":         json.dumps(cfg),
        "query":          make_query(proto),
        "queryHash":      str(random.randint(100000, 999999)),
        "dataTransforms": "{}",
        "filters":        "[]"
    }

def card_vc(x, y, w, h, col, fn, title):
    """
    Creates a KPI card showing a single aggregated number.
    col = column to aggregate (e.g. "close")
    fn  = 0=Sum, 1=Avg, 2=Min, 3=Max
    """
    proto = proto_card(col, fn)
    z = next_z()
    cfg = {
        "name": uuid.uuid4().hex[:20],
        "layouts": [{"id": 0, "position": {
            "x": x, "y": y, "z": z, "tabOrder": z, "height": h, "width": w
        }}],
        "singleVisual": {
            "visualType": "card",
            "projections": {"Values": [{"queryRef": qaname(col, fn)}]},
            "prototypeQuery": proto,
            "vcObjects": title_obj(title),
            "objects": {}
        }
    }
    return {
        "id":             random.randint(10**8, 2*10**9),
        "x": x, "y": y, "z": z, "width": w, "height": h,
        "config":         json.dumps(cfg),
        "query":          make_query(proto, is_card=True),
        "queryHash":      str(random.randint(100000, 999999)),
        "dataTransforms": "{}",
        "filters":        "[]"
    }

# ══════════════════════════════════════════════════════════════════════════════
# SECTION 4 — REPORT LAYOUT
# Define your pages and visuals here.
# Each page is a list of visual containers (xy_vc or card_vc calls).
# ══════════════════════════════════════════════════════════════════════════════

W, H = 1280, 720   # canvas size
CW   = W // 4      # card width for 4-across layout = 320

def mk_page(pid, name, display, ordinal, visuals):
    return {
        "id": pid, "name": name, "displayName": display,
        "filters": "[]", "ordinal": ordinal,
        "width": W, "height": H,
        "config": json.dumps({"relationships": [], "objects": {}}),
        "visualContainers": visuals
    }

# ── ADAPT THIS SECTION for your dataset ───────────────────────────────────────
pages = [
    mk_page(0, "ReportSection1", "Price Overview", 0, [
        xy_vc(0,   0, W, 340, "lineChart",   "date", "close",  0, "NVDA Daily Close Price ($)"),
        xy_vc(0, 340, W, 380, "columnChart", "date", "volume", 0, "Daily Trading Volume"),
    ]),
    mk_page(1, "ReportSection2", "Returns & Volatility", 1, [
        xy_vc(0,   0, W, 340, "lineChart", "date", "price_change_pct", 0, "Daily Return % (per Day)"),
        xy_vc(0, 340, W, 380, "areaChart", "date", "daily_range",      0, "Daily Price Range (Volatility)"),
    ]),
    mk_page(2, "ReportSection3", "Summary", 2, [
        card_vc(    0, 0, CW, 200, "close",           3, "All-Time High ($)"),
        card_vc(   CW, 0, CW, 200, "close",           2, "All-Time Low ($)"),
        card_vc( CW*2, 0, CW, 200, "price_change_pct",3, "Best Day Return (%)"),
        card_vc( CW*3, 0, CW, 200, "price_change_pct",2, "Worst Day Return (%)"),
        xy_vc(0, 200, W, 520, "lineChart", "date", "close", 0, "Full Price History (2021-2026)"),
    ]),
]

report_json = {
    "id": random.randint(10**6, 10**9),
    "resourcePackages": [],
    "sections": pages,
    "config": json.dumps({
        "version": "5.47",
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "version": "5.47", "type": 2}},
        "activeSectionIndex": 0,
        "settings": {}
    }),
    "layoutOptimization": 0
}

# ══════════════════════════════════════════════════════════════════════════════
# SECTION 5 — BUILD PBIR DEFINITION FILES
# ══════════════════════════════════════════════════════════════════════════════

definition_pbir = {
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
    "version": "4.0",
    "datasetReference": {
        "byConnection": {
            "connectionString": f"semanticmodelid={DATASET_ID}"
        }
    }
}

platform = {
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
    "metadata": {"type": "Report", "displayName": REPORT_NAME},
    "config": {"version": "2.0", "logicalId": "f2a9c3d1-7e4b-4f85-9c12-8b3a5e6d1f07"}
}

os.makedirs(REPORT_DIR, exist_ok=True)
report_json_path     = os.path.join(REPORT_DIR, 'report.json')
definition_pbir_path = os.path.join(REPORT_DIR, 'definition.pbir')
platform_path        = os.path.join(REPORT_DIR, '.platform')

with open(report_json_path,     'w', encoding='utf-8') as f:
    json.dump(report_json,     f, indent=2)
with open(definition_pbir_path, 'w', encoding='utf-8') as f:
    json.dump(definition_pbir, f, indent=2)
with open(platform_path,        'w', encoding='utf-8') as f:
    json.dump(platform,        f, indent=2)

print(f"PBIR files written to: {REPORT_DIR}")

# ── Base64-encode for Fabric API ──────────────────────────────────────────────
def b64(path):
    with open(path, 'rb') as f:
        return base64.b64encode(f.read()).decode('ascii')

parts = [
    {"path": "definition.pbir", "payload": b64(definition_pbir_path), "payloadType": "InlineBase64"},
    {"path": "report.json",     "payload": b64(report_json_path),     "payloadType": "InlineBase64"},
    {"path": ".platform",       "payload": b64(platform_path),        "payloadType": "InlineBase64"},
]

# ══════════════════════════════════════════════════════════════════════════════
# SECTION 6 — FABRIC API HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def poll_lro(operation_id):
    """Poll an async (202) operation until Succeeded or Failed."""
    url = f"{FABRIC_API}/operations/{operation_id}"
    for _ in range(60):
        time.sleep(3)
        r = requests.get(url, headers=HEADERS)
        if r.status_code == 200:
            body   = r.json()
            status = body.get('status', '')
            pct    = body.get('percentComplete', '')
            print(f"\r  LRO: {status} {pct}%   ", end='', flush=True)
            if status == 'Succeeded': print(); return True
            if status == 'Failed':
                print(); print(f"  Error: {body.get('error', {})}"); return False
    print("\nTimeout waiting for LRO."); return False

def call_fabric(method, url, body=None):
    """Make a Fabric API call and handle 200/201 (sync) or 202 (async LRO)."""
    r = requests.request(method, url, headers=HEADERS, json=body)

    if r.status_code == 401:
        print("  401 Unauthorized — Fabric API rejected token.")
        print("  Run: az login --use-device-code   then retry.")
        sys.exit(1)

    if r.status_code in (200, 201):
        return r.json() if r.text.strip() else {}

    if r.status_code == 202:
        op_id = r.headers.get('x-ms-operation-id') or r.headers.get('Operation-Id')
        print(f"  202 Accepted — async operation {op_id}")
        if op_id and poll_lro(op_id):
            rr = requests.get(f"{FABRIC_API}/operations/{op_id}/result", headers=HEADERS)
            return rr.json() if rr.status_code == 200 else {}
        return {}

    print(f"  FAILED ({r.status_code}): {r.text[:500]}")
    sys.exit(1)

# ══════════════════════════════════════════════════════════════════════════════
# SECTION 7 — DEPLOY
# Check if report already exists → update it; otherwise create it.
# ══════════════════════════════════════════════════════════════════════════════

print(f"\nSearching for '{REPORT_NAME}' in workspace ...")
items = call_fabric('GET', f"{FABRIC_API}/workspaces/{WORKSPACE_ID}/items?type=Report")
existing_id = next(
    (i['id'] for i in items.get('value', []) if i.get('displayName') == REPORT_NAME),
    None
)

definition_body = {"definition": {"parts": parts}}

if existing_id:
    print(f"  Found existing report: {existing_id}")
    print("  Calling updateDefinition ...")
    call_fabric('POST',
        f"{FABRIC_API}/workspaces/{WORKSPACE_ID}/reports/{existing_id}/updateDefinition?updateMetadata=true",
        definition_body
    )
    report_id = existing_id
else:
    print("  Not found. Calling createReport ...")
    definition_body['displayName'] = REPORT_NAME
    result    = call_fabric('POST', f"{FABRIC_API}/workspaces/{WORKSPACE_ID}/reports", definition_body)
    report_id = result.get('id')

print()
print("=" * 60)
print(f"  Report: {REPORT_NAME}")
if report_id:
    print(f"  ID:     {report_id}")
print(f"  URL:    https://app.powerbi.com/groups/{WORKSPACE_ID}")
print("=" * 60)
```

---

## 13. Running Everything End-to-End

Follow these steps **in order** for a brand new project:

```bash
# ── One-time setup ────────────────────────────────────────────────────────────

# 1. Install tools (as Administrator for npm)
npm install -g @powerbi-cli/powerbi-cli
pip install requests
# Install Azure CLI from: https://aka.ms/installazurecliwindows

# 2. Login to both auth systems
pbicli login                         # opens browser — sign in
az login --use-device-code           # shows code in terminal — open URL, enter code

# 3. Create workspace
pbicli workspace create --workspace "MyProject"
# Save the "id" from the output → paste into config.py as WORKSPACE_ID

# ── Per-project setup ─────────────────────────────────────────────────────────

# 4. Edit config.py
#    Set WORKSPACE_ID, DATASET_NAME, TABLE_NAME, REPORT_NAME, CSV_PATH

# 5. First run: push data (creates dataset)
py -3 push_data.py
# Output: "Dataset created: xxxx-xxxx-..."
# Copy that ID → paste into config.py as DATASET_ID

# 6. Create .platform file in report/ folder
#    (see Section 11 — use any UUID as logicalId, keep it fixed)

# 7. Deploy report
py -3 deploy_report.py
# Output: "Report deployed. URL: https://app.powerbi.com/groups/..."

# ── Subsequent runs (updating data or report) ──────────────────────────────────

# To refresh data only:
py -3 push_data.py

# To update report layout only:
# (edit the pages/visuals in deploy_report.py Section 4)
py -3 deploy_report.py

# To do both:
py -3 push_data.py && py -3 deploy_report.py
```

---

## 14. Errors Encountered and How They Were Solved

### Error 1: `EPERM: operation not permitted` during npm install
**Message:** `EPERM: operation not permitted, mkdir 'C:\Program Files\nodejs\node_modules\'`
**Cause:** npm tries to install to Program Files, which requires admin rights.
**Fix:** Open terminal as Administrator (right-click → "Run as administrator") then re-run `npm install -g @powerbi-cli/powerbi-cli`.

### Error 2: `unknown option '--name'` for pbicli workspace create
**Message:** `error: unknown option '--name'`
**Cause:** The flag is `--workspace`, not `--name`.
**Fix:**
```bash
# WRONG:
pbicli workspace create --name "test"
# RIGHT:
pbicli workspace create --workspace "test"
```

### Error 3: `unknown option '--url'` for pbicli rest
**Message:** `error: unknown option '--url'. Did you mean --uri?`
**Fix:** Use `--uri` not `--url`. Always use the full URL, never a relative path.

### Error 4: Git Bash converts `/v1.0/myorg/...` to a Windows path
**Cause:** Git Bash treats Unix absolute paths starting with `/` as local filesystem paths and converts `/v1.0/...` to `C:/Program Files/Git/v1.0/...`.
**Fix:** Always use the full URL in pbicli commands:
```bash
# WRONG (Git Bash will corrupt this):
pbicli rest --method GET --uri "/v1.0/myorg/groups/..."

# RIGHT:
pbicli rest --method GET --uri "https://api.powerbi.com/v1.0/myorg/groups/..."
```

### Error 5: `RequestedFileIsEncryptedOrCorrupted` when importing .pbix (old approach)
**Cause:** Files inside the .pbix ZIP were encoded as UTF-8 when they must be UTF-16 LE without BOM (`Report/Layout`, `Version`, `Metadata`, `Settings`).
**Fix (old approach):** Use `.encode('utf-16-le')` in Python when writing those files.
**Better fix (new approach):** Don't use .pbix at all. Deploy via Fabric API — no encoding issues exist.

### Error 6: `FileFormatUserException` when importing thin .pbix (old approach)
**Cause:** Tried to import a .pbix that had a `Connections` file but no `DataModel` binary. The import API requires an embedded `DataModel`.
**Fix (old approach):** Use a real sample .pbix as the base so the DataModel is present.
**Better fix (new approach):** Deploy via Fabric REST API which doesn't need DataModel at all.

### Error 7: Fabric API returns `401 Unauthorized`
**Cause:** The deploy script fell back to the pbicli token, which is scoped for `api.powerbi.com` and is rejected by `api.fabric.microsoft.com`.
**Diagnosis:** The error printed in the terminal was:
```
401 Unauthorized — Fabric API rejected the token.
The pbicli token works only with api.powerbi.com, not api.fabric.microsoft.com.
```
**Fix:**
```bash
az login --use-device-code
```
Then re-run the script. The script tries Azure CLI first and only falls back to pbicli if `az` is not found.

### Error 8: Azure CLI not found by Python subprocess
**Cause:** Python's `subprocess.run(['az', ...])` looks for `az` in the system PATH. On Windows, `az` is installed at `C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd` and may not be in the PATH seen by the Python process.
**Diagnosis:** First `az` candidate failed silently, script fell back to pbicli token.
**Fix:** Hardcode the full path in the candidates list:
```python
az_candidates = [
    'az',
    r'C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd',
    r'C:\Program Files (x86)\Microsoft SDKs\Azure\CLI2\wbin\az.cmd',
]
```

### Error 9: `UnicodeEncodeError` on Windows for print statements
**Message:** `UnicodeEncodeError: 'charmap' codec can't encode character '\u2192'`
**Cause:** Windows CMD/PowerShell defaults to cp1252 encoding which can't display Unicode arrows (`→`).
**Fix:** Replace special characters with ASCII equivalents in print statements.

### Error 10: `getDefinition` Fabric API call fails with 403
**Cause:** `getDefinition` requires both read AND write permissions. Read-only access is not enough.
**Fix:** Make sure your account has Contributor or Admin role in the workspace, not just Viewer.

---

## 15. Adapting This to Any Dataset

Follow these steps to deploy a report for a completely different CSV.

### Step 1: Identify your CSV columns

Open your CSV and list:
- Which column is the **time/category axis** (X axis) — e.g. `order_date`, `week`, `product_name`
- Which columns are **numeric measures** (Y axis) — e.g. `revenue`, `quantity`, `profit`
- Which aggregation makes sense for each: Sum, Avg, Min, or Max

### Step 2: Update config.py

```python
DATASET_NAME = 'Sales Data'
TABLE_NAME   = 'Sales'          # no spaces
REPORT_NAME  = 'Sales Report'
CSV_PATH     = os.path.join(HERE, 'sales_data.csv')
DATASET_ID   = None             # clear this to create a new dataset
```

### Step 3: Update the CSV reading in push_data.py

Change the column names to match your CSV:
```python
# For a sales CSV with columns: date, product, region, revenue, quantity, cost
for row in reader:
    date = row['date']          # your date column
    rev  = float(row['revenue'])
    qty  = int(row['quantity'])
    cost = float(row['cost'])
    # ... aggregate however makes sense for your data
```

Change the schema columns:
```python
'columns': [
    {'name': 'date',     'dataType': 'DateTime'},
    {'name': 'revenue',  'dataType': 'Double'},
    {'name': 'quantity', 'dataType': 'Int64'},
    {'name': 'cost',     'dataType': 'Double'},
    {'name': 'margin',   'dataType': 'Double'},   # derived: revenue - cost
]
```

### Step 4: Update the pages section in deploy_report.py

Replace the `pages` array with visuals for your data:

```python
# Pattern for any XY chart:
# xy_vc(x, y, width, height, visual_type, x_column, y_column, aggregation_fn, title)

# Pattern for any KPI card:
# card_vc(x, y, width, height, column, aggregation_fn, title)

# Common recipes:

# Sales over time (line chart, full width, top half of page):
xy_vc(0, 0, 1280, 360, "lineChart", "date", "revenue", 0, "Total Revenue by Day")

# Volume bar chart (full width, bottom half):
xy_vc(0, 360, 1280, 360, "columnChart", "date", "quantity", 0, "Units Sold by Day")

# KPI cards across top (4 across):
card_vc(0,   0, 320, 180, "revenue",  0, "Total Revenue")
card_vc(320, 0, 320, 180, "revenue",  3, "Best Day Revenue")
card_vc(640, 0, 320, 180, "quantity", 0, "Total Units Sold")
card_vc(960, 0, 320, 180, "margin",   1, "Avg Daily Margin")

# Horizontal bar chart (good for categorical data like product names):
xy_vc(0, 180, 1280, 540, "barChart", "product", "revenue", 0, "Revenue by Product")
```

### Step 5: Generate a new logicalId for .platform

```python
import uuid
print(uuid.uuid4())
# e.g. a1b2c3d4-e5f6-7890-abcd-ef1234567890
```

Paste this into `report/.platform` as the `logicalId`. Keep it fixed — this is the unique identity of your report in Fabric.

### Step 6: Run

```bash
py -3 push_data.py        # creates dataset, prints DATASET_ID
# paste DATASET_ID into config.py
py -3 deploy_report.py    # creates report
```

### Data type reference

| Python type | Power BI dataType |
|---|---|
| `str` date like `"2024-01-15T00:00:00Z"` | `DateTime` |
| `float` | `Double` |
| `int` | `Int64` |
| `str` text | `String` |
| `True/False` | `Boolean` |

---

## 16. Updating an Existing Report

### To refresh data (new CSV, same schema)

Just run push_data.py. It detects `DATASET_ID` is set, clears old rows, pushes fresh data. The report automatically shows the new data when opened in the browser — no report redeployment needed.

```bash
py -3 push_data.py
```

### To change the report layout (add a page, change a visual, change a title)

Edit the `pages` section in `deploy_report.py` Section 4. Then run:

```bash
py -3 deploy_report.py
```

The script calls `updateDefinition` on the existing report (it finds it by name). Your report URL stays the same. Anyone who has the report open just needs to refresh their browser.

### To change both data and layout at the same time

```bash
py -3 push_data.py && py -3 deploy_report.py
```

---

## 17. Full File Listing and Key IDs

### Files in this project

```
new approach/
├── NVDA.csv                   Source data (474,494 rows, minute OHLCV 2021-2026)
├── config.py                  Central configuration — edit this for new projects
├── push_data.py               Pushes data to Power BI push dataset
├── deploy_report.py           Builds PBIR and deploys via Fabric REST API
└── report/
    ├── .platform              Fabric item metadata (logicalId, displayName)
    ├── definition.pbir        Dataset binding — generated on each deploy
    └── report.json            Full report layout — generated on each deploy
```

### Key IDs from this project

```
Workspace ID  :  03be80ba-1c4e-4b78-ab77-7943b95bf6eb
Dataset ID    :  8939c304-3201-4325-9c05-26eb53e519af
Report ID     :  8ad357d4-99e4-474e-b5dd-e9b29ce3acc9
logicalId     :  f2a9c3d1-7e4b-4f85-9c12-8b3a5e6d1f07
```

### Token storage locations

```
pbicli token:  C:\Users\USERNAME\.powerbi-cli\accessTokens.json
Azure CLI:     C:\Users\USERNAME\.azure\  (managed automatically)
```

---

## 18. API Quick Reference

### Power BI REST API (for data — uses pbicli token)

```
Base: https://api.powerbi.com/v1.0/myorg

POST   /groups/{wid}/datasets                                   Create push dataset
POST   /groups/{wid}/datasets/{did}/tables/{tbl}/rows           Push rows
DELETE /groups/{wid}/datasets/{did}/tables/{tbl}/rows           Clear all rows
GET    /groups/{wid}/datasets                                   List datasets
DELETE /groups/{wid}/datasets/{did}                             Delete dataset
```

### Fabric REST API (for reports — uses Azure CLI token)

```
Base: https://api.fabric.microsoft.com/v1

GET    /workspaces/{wid}/items?type=Report                      List reports
POST   /workspaces/{wid}/reports                                Create report
POST   /workspaces/{wid}/reports/{rid}/getDefinition            Download report (NOTE: POST not GET)
POST   /workspaces/{wid}/reports/{rid}/updateDefinition         Update report
DELETE /workspaces/{wid}/reports/{rid}                          Delete report
GET    /operations/{operationId}                                Poll async operation
GET    /operations/{operationId}/result                         Get async result
```

### How the Fabric API handles async (202)

When you create or update a report, the API may return `202 Accepted` instead of `200 OK`. This means it is processing asynchronously. The response includes a header:
```
x-ms-operation-id: 32e9651b-f419-4226-96de-5fcb5e6216a4
```

Poll the operation URL every few seconds:
```
GET https://api.fabric.microsoft.com/v1/operations/32e9651b-f419-4226-96de-5fcb5e6216a4
```

Response while running:
```json
{"status": "Running", "percentComplete": 50}
```

Response when done:
```json
{"status": "Succeeded", "percentComplete": 100}
```

Then get the result:
```
GET https://api.fabric.microsoft.com/v1/operations/32e9651b-.../result
```

This returns the created/updated item with its `id`.

---

## Summary: Old Approach vs New Approach

| | Old (.pbix surgery) | New (PBIR + Fabric API) |
|---|---|---|
| Sample .pbix required | Yes — needed as DataModel donor | No |
| Binary DataModel | Yes — kept from sample | Not needed |
| Encoding | UTF-16 LE for most files | Plain UTF-8 everywhere |
| Deploy endpoint | `POST /imports` (binary blob) | `POST /reports` (JSON parts) |
| Update mechanism | Re-import full binary | `updateDefinition` (JSON only) |
| Auth tokens needed | 1 (pbicli) | 2 (pbicli for data + Azure CLI for reports) |
| Report definition on disk | Hidden inside ZIP | Readable JSON files in `report/` |
| Works if .pbix format changes | No — would break silently | Yes — API is versioned |
| Microsoft's direction | Legacy, heading for deprecation | Official current standard |

---

*Generated by Claude Code — Sonnet 4.6 — 2026-03-31*
