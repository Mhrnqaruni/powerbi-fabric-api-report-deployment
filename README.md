# Power BI as Code — Fabric REST API Report Deployment

> **Deploy Power BI reports from the terminal, no browser required.**
> Push any CSV dataset to Power BI and create a fully live, multi-page interactive report — entirely through REST APIs.
> No `.pbix` surgery. No binary files. No reverse-engineering internals.

---

## What This Repo Is

This repo documents and implements two generations of deploying Power BI reports programmatically:

| Folder | Approach | Status |
|---|---|---|
| `old-approach/` | `.pbix` surgery — ZIP manipulation, binary DataModel, UTF-16 encoding | Works but fragile |
| `new-approach/` | PBIR format + Fabric REST API v1 — plain JSON, no binary | **Recommended** |

The full story of why the old approach works but is wrong, and exactly how the new approach fixes it, is in:

**[`Correct-PowerBI-CLI.md`](./Correct-PowerBI-CLI.md)** ← start here

---

## Quick Result

Running the new approach on NVDA stock data (474,494 minute-level rows, 2021–2026) produces a **3-page live Power BI report** with 9 visuals:

- **Page 1 — Price Overview:** Daily close price line chart + volume bar chart
- **Page 2 — Returns & Volatility:** Daily return % line + price range area chart
- **Page 3 — Summary:** 4 KPI cards (all-time high/low, best/worst day) + full history line

Deployed in a single terminal session. No Power BI Desktop required. No `.pbix` file involved.

---

## Requirements

### Accounts
- Microsoft account with **Power BI Pro** or **Microsoft Fabric Free Trial** license
- Verify at: https://app.powerbi.com — if you can create workspaces, you have enough

### Software
| Tool | Version used | Install |
|---|---|---|
| Python | 3.8+ (used 3.10.6) | https://python.org |
| Node.js | 14+ (used v24.13.0) | https://nodejs.org |
| Power BI CLI | 1.3.3 | `npm install -g @powerbi-cli/powerbi-cli` (as admin) |
| Azure CLI | 2.x | https://aka.ms/installazurecliwindows |

### Python library
```bash
pip install requests
```

---

## Getting Started — New Approach (Recommended)

Follow these steps exactly in order. Full explanation of every step is in [`Correct-PowerBI-CLI.md`](./Correct-PowerBI-CLI.md).

### Step 1 — Install and log in

```bash
# Install Power BI CLI (open terminal as Administrator on Windows)
npm install -g @powerbi-cli/powerbi-cli

# Install Azure CLI from: https://aka.ms/installazurecliwindows

# Install Python library
pip install requests

# Login to Power BI (for data push)
pbicli login
# → Browser opens. Sign in. Token saved at ~/.powerbi-cli/accessTokens.json

# Login to Azure CLI (for Fabric API — report deployment)
az login --use-device-code
# → Shows a code in terminal. Open https://microsoft.com/devicelogin in any browser.
#   Enter the code, sign in with the same Microsoft account.
```

> **Why two logins?** The Power BI data API (`api.powerbi.com`) and the Fabric report API (`api.fabric.microsoft.com`) are separate services requiring separate OAuth tokens. This is the most important thing to understand. See [`Correct-PowerBI-CLI.md § 3`](./Correct-PowerBI-CLI.md#3-logging-in--two-different-auth-systems).

### Step 2 — Create a workspace

```bash
pbicli workspace create --workspace "MyProjectName"
```

The output includes an `id` field. Copy it — this is your `WORKSPACE_ID`.

> Use `--workspace`, not `--name`. `--name` does not exist and will throw an error.

### Step 3 — Configure the project

Open `new-approach/config.py` and fill in your values:

```python
WORKSPACE_ID = 'paste-your-workspace-id-here'
DATASET_ID   = None              # leave as None for first run
DATASET_NAME = 'My Dataset'
TABLE_NAME   = 'MyTable'         # no spaces
REPORT_NAME  = 'My Report'
CSV_PATH     = os.path.join(HERE, '../NVDA.csv')  # path to your CSV
```

### Step 4 — Push your data

```bash
cd new-approach
py -3 push_data.py
```

Output:
```
Aggregated: 1254 trading days
Creating push dataset 'NVDA Stock Data' ...
  Dataset created: xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx

>>> IMPORTANT: Paste this into config.py: DATASET_ID = 'xxxxxxxx-...' <<<
```

Paste that Dataset ID into `config.py`.

### Step 5 — Deploy the report

```bash
py -3 deploy_report.py
```

Output:
```
Auth: Azure CLI (Fabric scope) [correct]
Built PBIR definition files: ...
Searching for 'My Report' in workspace ...
  Not found. Calling createReport ...
  202 Accepted — async operation xxxxxxxx-...
  LRO: Succeeded 100%

============================================================
  Report: My Report
  ID:     xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
  URL:    https://app.powerbi.com/groups/YOUR_WORKSPACE_ID
============================================================
```

Open that URL in any browser. Your report is live.

### Step 6 — Updating later

```bash
# Refresh data only (new CSV, same schema):
py -3 push_data.py

# Update report layout only (changed visuals/pages in deploy_report.py):
py -3 deploy_report.py

# Both at once:
py -3 push_data.py && py -3 deploy_report.py
```

---

## Adapting to Your Own Dataset

The new approach works with **any CSV**. You only change three things:

**1. `config.py`** — names and paths  
**2. `push_data.py`** — CSV column names and aggregation logic  
**3. `deploy_report.py` Section 4** — the `pages` array with your visuals

### Visual building blocks

```python
# Line chart (great for time series):
xy_vc(x, y, width, height, "lineChart", "date_col", "value_col", 0, "Chart Title")

# Bar chart (great for categories):
xy_vc(x, y, width, height, "columnChart", "category_col", "amount_col", 0, "Title")

# KPI card (single number):
card_vc(x, y, width, height, "value_col", 3, "Max Value Label")

# Aggregation codes: 0=Sum  1=Avg  2=Min  3=Max
# Canvas is 1280 × 720 pixels
```

### Example: Sales dataset

```python
# config.py
DATASET_NAME = 'Sales Data'
TABLE_NAME   = 'Sales'
REPORT_NAME  = 'Sales Dashboard'

# deploy_report.py — pages section
pages = [
    mk_page(0, "ReportSection1", "Revenue", 0, [
        xy_vc(0,   0, 1280, 360, "lineChart",   "order_date", "revenue",  0, "Daily Revenue"),
        xy_vc(0, 360, 1280, 360, "columnChart", "region",     "revenue",  0, "Revenue by Region"),
    ]),
    mk_page(1, "ReportSection2", "KPIs", 1, [
        card_vc(  0, 0, 320, 200, "revenue",  0, "Total Revenue"),
        card_vc(320, 0, 320, 200, "revenue",  3, "Best Day"),
        card_vc(640, 0, 320, 200, "quantity", 0, "Units Sold"),
        card_vc(960, 0, 320, 200, "margin",   1, "Avg Margin"),
    ]),
]
```

See **[`Correct-PowerBI-CLI.md § 15`](./Correct-PowerBI-CLI.md#15-adapting-this-to-any-dataset)** for the complete step-by-step adaptation guide.

---

## Repo Structure

```
powerbi-fabric-api-report-deployment/
│
├── README.md                        ← this file
├── Correct-PowerBI-CLI.md           ← COMPLETE GUIDE — new approach (start here)
├── PowerBI-CLI.md                   ← OLD APPROACH guide — documented for reference
├── NVDA.csv                         ← example dataset (474k rows, NVIDIA stock 2021-2026)
│
├── new-approach/                    ← RECOMMENDED — Fabric REST API, PBIR format
│   ├── config.py                    ← edit this: workspace ID, dataset ID, names
│   ├── push_data.py                 ← Step 1: push CSV data to Power BI push dataset
│   ├── deploy_report.py             ← Step 2: build PBIR and deploy via Fabric API
│   └── report/
│       ├── .platform                ← Fabric item metadata (logicalId, displayName)
│       ├── definition.pbir          ← dataset binding — generated on deploy
│       └── report.json              ← full report layout — generated on deploy
│
└── old-approach/                    ← LEGACY — kept for reference only
    ├── push_to_powerbi.js           ← Node.js data push (still works)
    └── create_report.py             ← .pbix surgery (fragile — see docs for why)
```

---

## The Old Approach vs New Approach

If you want to understand why the old approach works but shouldn't be used for new projects, see [`PowerBI-CLI.md`](./PowerBI-CLI.md) for the full old documentation. Brief summary:

| | Old approach (`old-approach/`) | New approach (`new-approach/`) |
|---|---|---|
| How it deploys | Downloads `sample.pbix`, cracks open the ZIP, swaps internal files, reimports as binary blob | Sends plain JSON files to Fabric REST API |
| DataModel binary | Required — must be borrowed from a real `.pbix` | Not needed at all |
| Encoding | `Report/Layout`, `Version`, `Metadata` must be UTF-16 LE without BOM | Plain UTF-8 everywhere |
| What breaks it | Microsoft changing `.pbix` internals | Nothing — API is versioned |
| How to update | Full reimport of binary blob | `updateDefinition` — sends only changed JSON |
| Auth tokens needed | 1 (pbicli) | 2 (pbicli for data + Azure CLI for reports) |
| Microsoft's direction | Legacy, will be deprecated | Official current standard |

The old approach was a hard-won hack that proved the concept. The new approach is how Microsoft intends it to be done.

---

## Common Errors and Fixes

| Error | Cause | Fix |
|---|---|---|
| `EPERM: operation not permitted` | npm needs admin rights | Run terminal as Administrator |
| `unknown option '--name'` | Wrong pbicli flag | Use `--workspace` not `--name` |
| `401 Unauthorized` from Fabric API | pbicli token rejected by Fabric API | Run `az login --use-device-code` |
| `az` not found by Python script | Azure CLI not in PATH seen by subprocess | Script auto-tries the full install path |
| Empty response from pbicli rest | Git Bash converts `/v1.0/...` to Windows path | Always use full URL: `https://api.powerbi.com/...` |
| Visual renders blank (no error) | `queryRef` doesn't match `Name` in Select | Must match exactly: `Sum(TABLE.column)` |
| `RequestedFileIsEncryptedOrCorrupted` | Wrong encoding in old .pbix approach | Use new approach — no encoding issues |

Full error reference: [`Correct-PowerBI-CLI.md § 14`](./Correct-PowerBI-CLI.md#14-errors-encountered-and-how-they-were-solved)

---

## Key API Endpoints Reference

### Power BI REST API — for data (token from `pbicli login`)
```
Base: https://api.powerbi.com/v1.0/myorg

POST   /groups/{wid}/datasets                                   Create push dataset
POST   /groups/{wid}/datasets/{did}/tables/{tbl}/rows           Push rows
DELETE /groups/{wid}/datasets/{did}/tables/{tbl}/rows           Clear rows
```

### Fabric REST API — for reports (token from `az login`)
```
Base: https://api.fabric.microsoft.com/v1

GET    /workspaces/{wid}/items?type=Report                      List reports
POST   /workspaces/{wid}/reports                                Create report
POST   /workspaces/{wid}/reports/{rid}/updateDefinition         Update report layout
GET    /operations/{operationId}                                Poll async (202) result
```

---

## License

MIT — use freely, adapt for your own datasets and reports.

---

*Built with [Claude Code](https://claude.ai/code)*
