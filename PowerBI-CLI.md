# Power BI CLI — Complete Field Guide
### From Zero to a Fully-Built Report via API/CLI (No Browser Needed)

> **Date completed:** 2026-03-31
> **Environment:** Windows 10 Pro, Git Bash, Node.js v24, Python 3.10, Power BI Pro account
> **Dataset used:** NVDA.csv — 474,494 rows of NVIDIA minute-level OHLCV stock data (2021–2026)
> **End result:** 3-page interactive Power BI report with 9 visuals, fully bound to a live push dataset

---

## Table of Contents
1. [Prerequisites](#1-prerequisites)
2. [Installing the Power BI CLI (pbicli)](#2-installing-the-power-bi-cli-pbicli)
3. [Logging In](#3-logging-in)
4. [Creating a Workspace](#4-creating-a-workspace)
5. [Pushing Data — The Push Dataset Approach](#5-pushing-data--the-push-dataset-approach)
6. [Installing Python Libraries](#6-installing-python-libraries)
7. [Creating the Report — Architecture Decision](#7-creating-the-report--architecture-decision)
8. [The .pbix File Format — Deep Dive](#8-the-pbix-file-format--deep-dive)
9. [The Complete Report Script](#9-the-complete-report-script)
10. [Running Everything End-to-End](#10-running-everything-end-to-end)
11. [Errors Encountered and How They Were Solved](#11-errors-encountered-and-how-they-were-solved)
12. [Adapting This to Any Dataset](#12-adapting-this-to-any-dataset)
13. [Full File Listing](#13-full-file-listing)

---

## 1. Prerequisites

Before anything else, confirm these are installed:

```bash
node --version     # Need v14+, we had v24.13.0
npm --version      # Need v6+, we had v11.8.0
python --version   # or py -3 --version — Need 3.8+, we had 3.10.6
pip --version      # comes with Python
```

You also need:
- A **Microsoft account** with **Power BI Pro** or **Fabric Free trial** license
- Internet access to `api.powerbi.com`

> **CRITICAL — Windows PATH issue:**
> On Windows, Node.js is typically installed at `C:\Program Files\nodejs\`.
> Running `npm install -g` from a non-admin shell will throw `EPERM` because it tries to write to `C:\Program Files\nodejs\node_modules\`.
> **Fix:** Always open your terminal as Administrator when running `npm install -g`.

---

## 2. Installing the Power BI CLI (pbicli)

### Finding the correct package name

There are multiple fake/old Power BI npm packages. The correct one is:

```bash
npm install -g @powerbi-cli/powerbi-cli
```

| Package name | Status |
|---|---|
| `@powerbi-tools/cli` | Does NOT exist (404) |
| `powerbi-cli` | Old 2017 SDK, unrelated |
| `@powerbi-cli/powerbi-cli` | CORRECT — maintained by community, v1.3.3 |

### Admin permission requirement

```bash
# This will FAIL with EPERM if not admin:
npm install -g @powerbi-cli/powerbi-cli
# Error: EPERM: operation not permitted, mkdir 'C:\Program Files\nodejs\node_modules\@powerbi-cli'

# FIX: Open terminal as Administrator, then run the same command
```

### Verify installation

```bash
pbicli --help
# Should show the ASCII art banner and list of subgroups
```

---

## 3. Logging In

```bash
pbicli login
```

This opens a browser window for Microsoft OAuth authentication. After you sign in:
- Token is stored at `%USERPROFILE%\.powerbi-cli\accessTokens.json`
- Token structure: `{ "flow": "...", "powerbi": { "accessToken": "eyJ...", "expiresOn": 1234567890, "refreshToken": "..." }, "azure": null }`

### Verifying login works

```bash
pbicli workspace list
# Returns [] if you have no workspaces — that is NORMAL and means login succeeded
```

### Token storage location (important for scripting)

```python
import json, os
token_path = os.path.join(os.path.expanduser('~'), '.powerbi-cli', 'accessTokens.json')
TOKEN = json.load(open(token_path))['powerbi']['accessToken']
```

---

## 4. Creating a Workspace

```bash
pbicli workspace create --workspace "test"
```

**Returns:**
```json
{
  "isReadOnly": false,
  "isOnDedicatedCapacity": false,
  "id": "03be80ba-1c4e-4b78-ab77-7943b95bf6eb",
  "name": "test"
}
```

Save the `id` — this is your `WORKSPACE_ID` used in every subsequent API call.

### Important: `--uri` vs `--url`

When using `pbicli rest` for custom API calls, the flag is `--uri` (NOT `--url`):

```bash
pbicli rest --method GET --uri "https://api.powerbi.com/v1.0/myorg/groups/WORKSPACE_ID/datasets"
```

### Critical: Git Bash path conversion bug

**NEVER use relative paths like `/v1.0/myorg/...` with pbicli on Windows Git Bash.**
Git Bash converts Unix-style absolute paths like `/v1.0/...` to Windows paths like `C:/Program Files/Git/v1.0/...`.

```bash
# WRONG — Git Bash converts /v1.0/... to C:/Program Files/Git/v1.0/...
pbicli rest --method GET --uri "/v1.0/myorg/groups/..."

# CORRECT — Always use the full URL
pbicli rest --method GET --uri "https://api.powerbi.com/v1.0/myorg/groups/..."
```

---

## 5. Pushing Data — The Push Dataset Approach

Power BI has no "import CSV" API endpoint. Instead, you use the **Push Dataset** API:
- Create a dataset schema (table + column definitions)
- Push rows via HTTP POST in batches

We chose to **aggregate the 474k-row minute-level CSV to 1,254 daily rows** (OHLCV aggregation) because:
- Push dataset free/Pro limit: 1,000,000 rows/day, 200,000 rows total in dataset
- Daily data is more meaningful for reports
- Fewer API calls needed

### `push_to_powerbi.js` — Full annotated script

```javascript
const fs = require('fs');
const https = require('https');
const path = require('path');
const os = require('os');

// ── Config ──────────────────────────────────────────────────────────────────
const CSV_PATH    = path.join(__dirname, 'NVDA.csv');
const WORKSPACE_ID = 'YOUR_WORKSPACE_ID_HERE';
const DATASET_NAME = 'NVDA Stock Data';
const TABLE_NAME   = 'NVDA_Daily';           // Table name — used later in report visuals
const API_BASE     = 'api.powerbi.com';

// ── Read token from pbicli storage ──────────────────────────────────────────
function getToken() {
  const tokenPath = path.join(os.homedir(), '.powerbi-cli', 'accessTokens.json');
  return JSON.parse(fs.readFileSync(tokenPath, 'utf8')).powerbi.accessToken;
}

// ── Generic HTTPS helper ─────────────────────────────────────────────────────
function apiCall(method, urlPath, body) {
  return new Promise((resolve, reject) => {
    const bodyStr = body ? JSON.stringify(body) : '';
    const options = {
      hostname: API_BASE,
      path: urlPath,         // e.g. /v1.0/myorg/groups/WORKSPACE_ID/datasets
      method,
      headers: {
        'Authorization': `Bearer ${getToken()}`,
        'Content-Type': 'application/json',
        ...(bodyStr ? { 'Content-Length': Buffer.byteLength(bodyStr) } : {}),
      },
    };
    const req = https.request(options, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => {
        if (res.statusCode >= 400) reject(new Error(`HTTP ${res.statusCode}: ${data}`));
        else resolve(data ? JSON.parse(data) : {});
      });
    });
    req.on('error', reject);
    if (bodyStr) req.write(bodyStr);
    req.end();
  });
}

// ── Step 1: Aggregate minute data → daily OHLCV ──────────────────────────────
// CSV format: datetime,open,high,low,close,volume
// datetime example: "2021-03-09 13:52:00+00:00"
const lines = fs.readFileSync(CSV_PATH, 'utf8').trim().split('\n');
lines.shift(); // remove header

const dailyMap = {};
for (const line of lines) {
  const [datetime, open, high, low, close, volume] = line.split(',');
  const date = datetime.split(' ')[0]; // "YYYY-MM-DD"
  if (!dailyMap[date]) {
    dailyMap[date] = {
      date, open: parseFloat(open), high: parseFloat(high),
      low: parseFloat(low), close: parseFloat(close), volume: parseInt(volume)
    };
  } else {
    const d = dailyMap[date];
    d.high   = Math.max(d.high, parseFloat(high));
    d.low    = Math.min(d.low,  parseFloat(low));
    d.close  = parseFloat(close);           // last close of day
    d.volume += parseInt(volume);
  }
}

const daily = Object.values(dailyMap).sort((a, b) => a.date.localeCompare(b.date));
// daily now has 1,254 rows for NVDA from 2021-03-09 to 2026-03-06

// ── Step 2: Create the Push Dataset schema ───────────────────────────────────
// Valid dataTypes: DateTime, Double, Int64, Boolean, String
const schema = {
  name: DATASET_NAME,
  defaultMode: 'Push',   // IMPORTANT: must be "Push" not "Streaming"
  tables: [{
    name: TABLE_NAME,
    columns: [
      { name: 'date',             dataType: 'DateTime' },
      { name: 'open',             dataType: 'Double'   },
      { name: 'high',             dataType: 'Double'   },
      { name: 'low',              dataType: 'Double'   },
      { name: 'close',            dataType: 'Double'   },
      { name: 'volume',           dataType: 'Int64'    },
      { name: 'price_change',     dataType: 'Double'   },  // close - prev_close
      { name: 'price_change_pct', dataType: 'Double'   },  // % change
      { name: 'daily_range',      dataType: 'Double'   },  // high - low
    ],
  }],
};

// ── Step 3: Push data in batches ─────────────────────────────────────────────
async function main() {
  // Create dataset
  const created = await apiCall(
    'POST',
    `/v1.0/myorg/groups/${WORKSPACE_ID}/datasets`,
    schema
  );
  const datasetId = created.id;  // SAVE THIS — needed for report creation

  // Build enriched rows
  const rows = daily.map((d, i) => {
    const prev = i > 0 ? daily[i - 1] : null;
    return {
      date:             new Date(d.date + 'T00:00:00Z').toISOString(),  // ISO 8601
      open:             parseFloat(d.open.toFixed(4)),
      high:             parseFloat(d.high.toFixed(4)),
      low:              parseFloat(d.low.toFixed(4)),
      close:            parseFloat(d.close.toFixed(4)),
      volume:           d.volume,
      price_change:     prev ? parseFloat((d.close - prev.close).toFixed(4)) : 0,
      price_change_pct: prev ? parseFloat(((d.close - prev.close) / prev.close * 100).toFixed(4)) : 0,
      daily_range:      parseFloat((d.high - d.low).toFixed(4)),
    };
  });

  // Push in batches of 1,000
  // Power BI push dataset limit: 10,000 rows per POST (we use 1,000 to be safe)
  const BATCH = 1000;
  for (let i = 0; i < rows.length; i += BATCH) {
    await apiCall(
      'POST',
      `/v1.0/myorg/groups/${WORKSPACE_ID}/datasets/${datasetId}/tables/${TABLE_NAME}/rows`,
      { rows: rows.slice(i, i + BATCH) }
    );
  }
}

main();
```

**Run it:**
```bash
node push_to_powerbi.js
```

---

## 6. Installing Python Libraries

```bash
pip install pbipy      # Power BI REST API Python wrapper (v2.13.0)
pip install requests   # HTTP library (usually already installed)
```

`pbipy` was used to understand the API structure. The final report script uses `requests` directly.

### Why Python instead of Node.js for the report?

The report creation requires building a `.pbix` binary file (ZIP format). Python's built-in `zipfile` module is cleaner for this than Node.js. The push dataset script stayed in Node.js since it was already working.

---

## 7. Creating the Report — Architecture Decision

### Why you CANNOT just use the Power BI REST API to create a report with visuals

The Power BI REST API **does NOT have** an endpoint like:
```
POST /v1.0/myorg/groups/{id}/reports   ← Does NOT exist (returns 404)
```

There is no API to say "create a report with these charts". The only way to create a report programmatically is to **import a `.pbix` file** via:
```
POST /v1.0/myorg/groups/{groupId}/imports?datasetDisplayName=MyReport
```

### What is a .pbix file?

A `.pbix` is a **ZIP archive** containing multiple files that define the report layout and data model. When imported, Power BI:
1. Extracts the embedded data model (SSAS Tabular binary = `DataModel` file)
2. Creates a dataset from it
3. Creates a report from the `Report/Layout` JSON

### The approach we used: Modify a real .pbix

Creating a `.pbix` from scratch requires generating the `DataModel` binary (SSAS Tabular format) which is extremely complex.

**Solution:** Download a real sample `.pbix` from Microsoft, use it as a structural base (its DataModel passes validation), swap in our NVDA layout, and rebind the report to our push dataset.

```
Microsoft sample .pbix  ─────────────────────────────────────────────┐
                                                                      │
Replace Report/Layout ──► Modified .pbix ──► Import to Power BI ──► Report
Replace Connections   ──►                ──► Rebind to push DS   ──► (NVDA data)
Keep DataModel        ──►                ──► Delete temp dataset
```

### Downloading the sample

```bash
node -e "
const https = require('https');
const fs = require('fs');
const url = 'https://raw.githubusercontent.com/microsoft/powerbi-desktop-samples/main/new-power-bi-service-samples/Store%20Sales.pbix';
const file = fs.createWriteStream('sample.pbix');
https.get(url, res => { res.pipe(file); file.on('finish', () => file.close()); });
"
```

---

## 8. The .pbix File Format — Deep Dive

This section documents exactly what we discovered by inspecting a real `.pbix` file from Microsoft. **This knowledge is not publicly documented in one place.**

### Files inside the .pbix ZIP

| File | Encoding | Required | Description |
|---|---|---|---|
| `[Content_Types].xml` | UTF-8 | YES | OPC content type manifest — lists all files with their MIME types |
| `_rels/.rels` | UTF-8 | YES | OPC relationship file — links root to `docProps/custom.xml` |
| `Version` | **UTF-16 LE** | YES | Single string like `1.25` |
| `Metadata` | **UTF-16 LE** | YES | JSON: version, creator, description |
| `Settings` | **UTF-16 LE** | YES | JSON: query settings, version |
| `Report/Layout` | **UTF-16 LE** | YES | JSON: all pages, visuals, config |
| `Connections` | UTF-8 | YES* | JSON: links report to a published dataset |
| `DataModel` | Binary (SSAS) | YES* | Compressed SSAS Tabular model |
| `SecurityBindings` | Binary | NO | Sensitivity label data |
| `DiagramLayout` | UTF-16 LE | NO | Model diagram view positions |
| `DiagramState` | UTF-16 LE | NO | Model diagram state |
| `docProps/custom.xml` | UTF-8 | YES | Office custom properties XML |

> `*` Either `DataModel` OR `Connections` must be present. `DataModel` embeds the data. `Connections` links to an existing published dataset (thin report).
> For importing via API, **`DataModel` is required**. The API rejects files without it even if `Connections` is present. That is why we modified a real `.pbix` instead of building one from scratch.

### CRITICAL: Encoding rules

```python
# WRONG — UTF-8 encoding causes "RequestedFileIsEncryptedOrCorrupted"
z.writestr('Version', '1.25')
z.writestr('Report/Layout', json.dumps(layout))

# CORRECT — UTF-16 LE without BOM
z.writestr('Version',       '1.25'.encode('utf-16-le'))
z.writestr('Report/Layout', json.dumps(layout).encode('utf-16-le'))

# These files stay UTF-8:
z.writestr('[Content_Types].xml', content_types_xml.encode('utf-8'))
z.writestr('_rels/.rels',         rels_xml.encode('utf-8'))
z.writestr('Connections',         json.dumps(connections).encode('utf-8'))
z.writestr('docProps/custom.xml', docprops_xml.encode('utf-8'))
```

### The `[Content_Types].xml` format

```xml
<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="png" ContentType=""/>
  <Default Extension="xml" ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml"/>
  <Override PartName="/Version"         ContentType=""/>
  <Override PartName="/DataModel"       ContentType=""/>
  <Override PartName="/Report/Layout"   ContentType=""/>
  <Override PartName="/Settings"        ContentType="application/json"/>
  <Override PartName="/Metadata"        ContentType="application/json"/>
  <Override PartName="/Connections"     ContentType=""/>
  <Override PartName="/SecurityBindings" ContentType=""/>
  <Override PartName="/docProps/custom.xml" ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml"/>
</Types>
```

> Every file in the ZIP must have an `<Override>` entry. Missing entries will cause import failures.

### The `_rels/.rels` file

```xml
<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties"
    Target="docProps/custom.xml"/>
</Relationships>
```

### The `Metadata` file (UTF-16 LE JSON)

```json
{
  "Version": 5,
  "AutoCreatedRelationships": [],
  "FileDescription": "NVDA Stock Analysis Report",
  "CreatedFrom": "Cloud",
  "CreatedFromRelease": "2022.11"
}
```

### The `Connections` file (UTF-8 JSON)

Used to link the report to an existing published dataset:

```json
{
  "Version": 3,
  "RemoteArtifacts": [
    {
      "DatasetId": "YOUR_PUSH_DATASET_ID",
      "ReportId": "any-uuid-v4-here"
    }
  ]
}
```

### The `Report/Layout` file (UTF-16 LE JSON) — Full Structure

```json
{
  "id": 123456789,
  "resourcePackages": [],
  "sections": [ /* array of pages */ ],
  "config": "{\"version\":\"5.47\",\"themeCollection\":{\"baseTheme\":{\"name\":\"CY24SU10\",\"version\":\"5.47\",\"type\":2}},\"activeSectionIndex\":0,\"settings\":{}}",
  "layoutOptimization": 0
}
```

#### Page structure

```json
{
  "id": 0,
  "name": "ReportSection1",       // internal name — no spaces
  "displayName": "Price Overview", // shown to user
  "filters": "[]",
  "ordinal": 0,                    // 0-indexed page order
  "width": 1280,
  "height": 720,
  "config": "{\"relationships\":[],\"objects\":{}}",
  "visualContainers": [ /* array of visuals */ ]
}
```

#### Visual container (outer structure)

```json
{
  "id": 1793752430,          // random integer
  "x": 0.0,
  "y": 0.0,
  "z": 1000.0,               // stacking order (increment by 1000 per visual)
  "width": 1280.0,
  "height": 340.0,
  "config": "{ ... }",       // JSON string — see below
  "query": "{ ... }",        // JSON string — the actual data query
  "queryHash": "123456",     // can be any string
  "dataTransforms": "{}",
  "filters": "[]"
}
```

#### Visual config (inside the `config` JSON string)

```json
{
  "name": "a3f2c1b4d5e6f7a8b9c0",   // unique hex string (20 chars)
  "layouts": [{
    "id": 0,
    "position": {
      "x": 0, "y": 0, "z": 1000,
      "tabOrder": 1000,
      "height": 340, "width": 1280
    }
  }],
  "singleVisual": {
    "visualType": "lineChart",       // see visual types below
    "projections": {
      "Category": [{"queryRef": "NVDA_Daily.date", "active": true}],
      "Y":        [{"queryRef": "Sum(NVDA_Daily.close)"}]
    },
    "prototypeQuery": { /* see query structure */ },
    "vcObjects": {
      "title": [{
        "properties": {
          "show": {"expr": {"Literal": {"Value": "true"}}},
          "text": {"expr": {"Literal": {"Value": "'NVDA Close Price'"}}}
        }
      }]
    },
    "objects": {}
  }
}
```

#### Visual types and their projection keys

| visualType | Projection keys | Notes |
|---|---|---|
| `lineChart` | `Category`, `Y` | X axis + Y values |
| `columnChart` | `Category`, `Y` | Vertical bars |
| `barChart` | `Category`, `Y` | Horizontal bars |
| `areaChart` | `Category`, `Y` | Filled area under line |
| `card` | `Values` | Single KPI number |
| `pieChart` | `Category`, `Y` | Pie/donut |
| `scatterChart` | `X`, `Y`, `Details` | XY scatter |
| `tableEx` | `Values` | Table visual |
| `multiRowCard` | `Values` | Multi-field card |

#### The `prototypeQuery` — how data binding works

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

#### Aggregation function codes

| Code | Function | Use case |
|---|---|---|
| `0` | Sum | Revenue, volume totals |
| `1` | Average | Avg price, avg return |
| `2` | Min | Lowest price |
| `3` | Max | Highest price |
| `4` | Count | Number of records |

#### The `query` field (inside the outer visual container)

```json
{
  "Commands": [{
    "SemanticQueryDataShapeCommand": {
      "Query": { /* same as prototypeQuery */ },
      "Binding": {
        "Primary": {
          "Groupings": [
            {"Projections": [0, 1]}   // [0] for card, [0, 1] for chart
          ]
        },
        "DataReduction": {
          "DataVolume": 4,
          "Primary": {
            "Window": {"Count": 1000}  // for time series; use "Top": {} for cards
          }
        },
        "Version": 1
      },
      "ExecutionMetricsKind": 1
    }
  }]
}
```

#### Projections vs queryRef naming convention

The `queryRef` in `projections` must **exactly match** the `Name` field in the corresponding `Select` entry:

```
Select entry:                         Matching queryRef:
─────────────────────────────────────────────────────
{"Column": ..., "Name": "NVDA_Daily.date"}   →  "NVDA_Daily.date"
{"Aggregation": ..., "Name": "Sum(NVDA_Daily.close)"}   →  "Sum(NVDA_Daily.close)"
{"Aggregation": ..., "Name": "Max(NVDA_Daily.high)"}    →  "Max(NVDA_Daily.high)"
```

Pattern for raw columns: `"TABLE_NAME.COLUMN_NAME"`
Pattern for aggregations: `"FunctionName(TABLE_NAME.COLUMN_NAME)"`

---

## 9. The Complete Report Script

Save as `create_report.py`. Run with `py -3 create_report.py`.

```python
"""
create_report.py
Builds an NVDA stock analysis report in Power BI.
Requires: sample.pbix in same directory (downloaded from Microsoft samples)
"""

import zipfile, io, json, os, sys, uuid, time, random
import requests

# ── CONFIGURATION — change these for a new project ───────────────────────────
WORKSPACE_ID = 'YOUR_WORKSPACE_ID'           # from: pbicli workspace create
DATASET_ID   = 'YOUR_PUSH_DATASET_ID'        # from: push_to_powerbi.js output
REPORT_NAME  = 'NVDA Analysis'
TABLE        = 'NVDA_Daily'                  # must match table name in push dataset
SAMPLE_PBIX  = os.path.join(os.path.dirname(__file__), 'sample.pbix')
OUT_PBIX     = os.path.join(os.path.dirname(__file__), 'NVDA_Report.pbix')
API          = 'https://api.powerbi.com/v1.0/myorg'

# ── AUTH — reads token from pbicli ───────────────────────────────────────────
_token_file = os.path.join(os.path.expanduser('~'), '.powerbi-cli', 'accessTokens.json')
TOKEN   = json.load(open(_token_file))['powerbi']['accessToken']
HEADERS = {'Authorization': f'Bearer {TOKEN}', 'Content-Type': 'application/json'}

# ── ENCODING ──────────────────────────────────────────────────────────────────
def utf16(text):
    """Encode text/dict/list as UTF-16 LE (no BOM) — required for Layout, Metadata, etc."""
    if isinstance(text, (dict, list)):
        text = json.dumps(text, ensure_ascii=False)
    return text.encode('utf-16-le')

# ── QUERY HELPERS ─────────────────────────────────────────────────────────────
SRC    = lambda:       {"SourceRef": {"Source": "n"}}
COL    = lambda p:     {"Column":    {"Expression": SRC(), "Property": p}}
AGG    = lambda p, fn: {"Aggregation": {"Expression": COL(p), "Function": fn}}
qname  = lambda p:     f"{TABLE}.{p}"                        # "NVDA_Daily.date"
qaname = lambda p, fn: f"{['Sum','Avg','Min','Max'][fn]}({TABLE}.{p})"  # "Sum(NVDA_Daily.close)"

def proto_xy(x_col, y_col, y_fn):
    """prototypeQuery for a chart with X axis and Y values."""
    return {
        "Version": 2,
        "From": [{"Name": "n", "Entity": TABLE, "Type": 0}],
        "Select": [
            {**COL(x_col), "Name": qname(x_col)},
            {**AGG(y_col, y_fn), "Name": qaname(y_col, y_fn)},
        ],
        "OrderBy": [{"Direction": 1, "Expression": COL(x_col)}]
    }

def proto_card(col, fn):
    """prototypeQuery for a single-value KPI card."""
    return {
        "Version": 2,
        "From": [{"Name": "n", "Entity": TABLE, "Type": 0}],
        "Select": [{**AGG(col, fn), "Name": qaname(col, fn)}],
    }

def make_query(proto, is_card=False):
    """Wraps prototypeQuery in the SemanticQueryDataShapeCommand format."""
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

# ── VISUAL BUILDERS ───────────────────────────────────────────────────────────
_z = 0
def next_z():
    global _z; _z += 1000; return _z

def title_obj(text):
    """Visual container object for the title bar."""
    return {"title": [{"properties": {
        "show":     {"expr": {"Literal": {"Value": "true"}}},
        "text":     {"expr": {"Literal": {"Value": f"'{text}'"}}},
        "fontSize": {"expr": {"Literal": {"Value": "'12'"}}},
    }}]}

def xy_vc(x, y, w, h, vtype, x_col, y_col, y_fn, title):
    """Creates a visual container for lineChart, columnChart, areaChart, barChart."""
    proto = proto_xy(x_col, y_col, y_fn)
    z = next_z()
    cfg = {
        "name": uuid.uuid4().hex[:20],
        "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": z, "tabOrder": z, "height": h, "width": w}}],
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
        "id": random.randint(10**8, 2*10**9),
        "x": x, "y": y, "z": z, "width": w, "height": h,
        "config":       json.dumps(cfg),
        "query":        make_query(proto),
        "queryHash":    str(random.randint(100000, 999999)),
        "dataTransforms": "{}",
        "filters":      "[]"
    }

def card_vc(x, y, w, h, col, fn, title):
    """Creates a KPI card visual container."""
    proto = proto_card(col, fn)
    z = next_z()
    cfg = {
        "name": uuid.uuid4().hex[:20],
        "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": z, "tabOrder": z, "height": h, "width": w}}],
        "singleVisual": {
            "visualType": "card",
            "projections": {"Values": [{"queryRef": qaname(col, fn)}]},
            "prototypeQuery": proto,
            "vcObjects": title_obj(title),
            "objects": {}
        }
    }
    return {
        "id": random.randint(10**8, 2*10**9),
        "x": x, "y": y, "z": z, "width": w, "height": h,
        "config":       json.dumps(cfg),
        "query":        make_query(proto, is_card=True),
        "queryHash":    str(random.randint(100000, 999999)),
        "dataTransforms": "{}",
        "filters":      "[]"
    }

# ── REPORT LAYOUT — 3 pages ───────────────────────────────────────────────────
W, H = 1280, 720   # standard Power BI canvas
CW = W // 4        # card width = 320

def mk_page(pid, name, display, ordinal, visuals):
    return {
        "id": pid, "name": name, "displayName": display,
        "filters": "[]", "ordinal": ordinal, "width": W, "height": H,
        "config": json.dumps({"relationships": [], "objects": {}}),
        "visualContainers": visuals
    }

pages = [
    mk_page(0, "ReportSection1", "Price Overview", 0, [
        xy_vc(0,   0, W, 340, "lineChart",   "date", "close",  0, "NVDA Daily Close Price ($)"),
        xy_vc(0, 340, W, 380, "columnChart", "date", "volume", 0, "Daily Trading Volume"),
    ]),
    mk_page(1, "ReportSection2", "Returns & Volatility", 1, [
        xy_vc(0,   0, W, 340, "lineChart", "date", "price_change_pct", 0, "Daily Return %"),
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

layout = {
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

# ── BUILD .pbix ───────────────────────────────────────────────────────────────
# Strategy: copy all files from sample.pbix, replace Layout + Connections + Metadata
connections_new = json.dumps({
    "Version": 3,
    "RemoteArtifacts": [{"DatasetId": DATASET_ID, "ReportId": str(uuid.uuid4())}]
}).encode('utf-8')

metadata_new = utf16({
    "Version": 5,
    "AutoCreatedRelationships": [],
    "FileDescription": REPORT_NAME,
    "CreatedFrom": "Cloud",
    "CreatedFromRelease": "2022.11"
})

pbix_buf = io.BytesIO()
with zipfile.ZipFile(SAMPLE_PBIX, 'r') as src_zip:
    with zipfile.ZipFile(pbix_buf, 'w', zipfile.ZIP_DEFLATED) as dst_zip:
        for item in src_zip.infolist():
            if item.filename == 'Report/Layout':
                dst_zip.writestr(item, utf16(layout))
            elif item.filename == 'Connections':
                dst_zip.writestr(item, connections_new)
            elif item.filename == 'Metadata':
                dst_zip.writestr(item, metadata_new)
            else:
                dst_zip.writestr(item, src_zip.read(item.filename))

pbix_data = pbix_buf.getvalue()
with open(OUT_PBIX, 'wb') as f:
    f.write(pbix_data)

# ── IMPORT ────────────────────────────────────────────────────────────────────
r = requests.post(
    f"{API}/groups/{WORKSPACE_ID}/imports?datasetDisplayName={REPORT_NAME}&nameConflict=Abort",
    headers={'Authorization': f'Bearer {TOKEN}'},
    files={'file': ('report.pbix', pbix_data, 'application/octet-stream')}
)
if r.status_code not in (200, 202):
    print(f"FAILED ({r.status_code}): {r.text}")
    sys.exit(1)

import_id = r.json()['id']

# Poll until done
for _ in range(30):
    time.sleep(4)
    r2 = requests.get(f"{API}/groups/{WORKSPACE_ID}/imports/{import_id}", headers=HEADERS)
    state = r2.json().get('importState', '')
    if state == 'Succeeded': break
    if state == 'Failed': print("Failed:", r2.text); sys.exit(1)

result          = r2.json()
report_id       = result['reports'][0]['id']
temp_dataset_id = result['datasets'][0]['id'] if result.get('datasets') else None

# ── REBIND to push dataset ────────────────────────────────────────────────────
# This replaces the sample DataModel with our push dataset
requests.post(
    f"{API}/groups/{WORKSPACE_ID}/reports/{report_id}/Rebind",
    headers=HEADERS, json={"datasetId": DATASET_ID}
)

# ── CLEAN UP temp dataset ─────────────────────────────────────────────────────
if temp_dataset_id and temp_dataset_id != DATASET_ID:
    requests.delete(f"{API}/groups/{WORKSPACE_ID}/datasets/{temp_dataset_id}", headers=HEADERS)

print(f"Report live: https://app.powerbi.com/groups/{WORKSPACE_ID}")
```

---

## 10. Running Everything End-to-End

For a brand new project, execute in this exact order:

```bash
# 1. Install CLI (as Administrator)
npm install -g @powerbi-cli/powerbi-cli

# 2. Login (browser opens)
pbicli login

# 3. Create workspace
pbicli workspace create --workspace "MyProject"
# → Save the "id" field from the output

# 4. Download sample .pbix (needed as template base)
node -e "
const https=require('https'),fs=require('fs');
https.get('https://raw.githubusercontent.com/microsoft/powerbi-desktop-samples/main/new-power-bi-service-samples/Store%20Sales.pbix',
  r=>r.pipe(fs.createWriteStream('sample.pbix')));
"

# 5. Edit push_to_powerbi.js — set WORKSPACE_ID
# 6. Run data push
node push_to_powerbi.js
# → Save the "Dataset ID" from the output

# 7. Edit create_report.py — set WORKSPACE_ID and DATASET_ID
# 8. Run report creation
py -3 create_report.py

# 9. Open in browser
# https://app.powerbi.com → workspace → NVDA Analysis
```

---

## 11. Errors Encountered and How They Were Solved

### Error 1: `npm install -g` — EPERM (permission denied)
**Message:** `EPERM: operation not permitted, mkdir 'C:\Program Files\nodejs\node_modules\'`
**Cause:** npm tries to install to `C:\Program Files\` which requires admin rights
**Fix:** Run terminal as Administrator

### Error 2: `pbicli workspace create --name` — unknown option
**Message:** `error: unknown option '--name'`
**Fix:** The flag is `--workspace`, not `--name`
```bash
# WRONG:  pbicli workspace create --name "test"
# RIGHT:  pbicli workspace create --workspace "test"
```

### Error 3: `pbicli rest --url` — unknown option
**Message:** `error: unknown option '--url'. Did you mean --uri?`
**Fix:** Use `--uri` not `--url`

### Error 4: `pbicli rest` returns empty output (silent failure)
**Cause:** On Windows Git Bash, paths like `/v1.0/myorg/...` are converted to `C:/Program Files/Git/v1.0/myorg/...` — the request goes to the wrong URL and returns empty.
**Fix:** Always use full URL: `https://api.powerbi.com/v1.0/myorg/...`

### Error 5: `pbicli rest --body @{file.json}` — empty response
**Cause:** The `@{file}` syntax works in PowerShell but behaves unexpectedly in Git Bash.
**Fix:** Use Node.js `https` module with direct API calls instead:
```javascript
// Direct HTTPS call bypasses pbicli entirely — more reliable
const req = https.request({hostname: 'api.powerbi.com', path: '/v1.0/myorg/...', ...});
```

### Error 6: Python requests `ConnectTimeoutError` to api.powerbi.com
**Cause:** Making too many rapid API calls causes rate limiting / temporary blocking
**Fix:** Space out API calls; retry with delay; the Node.js approach didn't have this issue

### Error 7: Import returns `RequestedFileIsEncryptedOrCorrupted` (400)
**Cause:** The hand-crafted `.pbix` had wrong encoding (UTF-8 instead of UTF-16 LE for `Version`, `Metadata`, `Settings`, `Report/Layout`)
**Fix:** Encode all internal content files as UTF-16 LE without BOM:
```python
z.writestr('Version', '1.25'.encode('utf-16-le'))
z.writestr('Report/Layout', json.dumps(layout).encode('utf-16-le'))
```

### Error 8: Import returns `DuplicatePackageNotFoundError` (400)
**Cause:** Using `nameConflict=Overwrite` but no existing report with that name exists
**Fix:** Use `nameConflict=Abort` for first import; use `Overwrite` only when re-importing an existing report

### Error 9: Import returns `FileFormatUserException` (400)
**Cause:** Trying to import a thin `.pbix` (report with `Connections` file but no `DataModel`). The Power BI import API requires an embedded `DataModel` binary.
**Fix:** Use a real `.pbix` as the base (which has a valid `DataModel`) and only replace the `Report/Layout`, `Connections`, and `Metadata` files.

### Error 10: UnicodeEncodeError in Python print statements
**Message:** `UnicodeEncodeError: 'charmap' codec can't encode character '\u2192'`
**Cause:** Windows CMD/PowerShell defaults to cp1252 encoding which can't display Unicode arrows
**Fix:** Replace `→` and similar characters with ASCII alternatives in print statements

---

## 12. Adapting This to Any Dataset

### Step 1: Prepare your CSV

Your CSV needs a consistent structure. Identify:
- Which column is the **date/time axis** (X axis)
- Which columns are **numeric measures** (Y values)
- What **aggregations** make sense (Sum, Max, Min, Avg)

### Step 2: Update `push_to_powerbi.js`

Change:
```javascript
const CSV_PATH    = './YOUR_DATA.csv';
const DATASET_NAME = 'Your Dataset Name';
const TABLE_NAME   = 'YourTableName';   // no spaces
```

Change the `schema.tables[0].columns` array to match your column names and types.

Change the row aggregation logic to match your CSV structure.

Change the derived columns (we added `price_change`, `price_change_pct`, `daily_range` for stock data).

### Step 3: Update `create_report.py`

Change:
```python
TABLE        = 'YourTableName'      # must match TABLE_NAME in push script
DATASET_ID   = 'YOUR_DATASET_ID'    # from push script output
REPORT_NAME  = 'Your Report Name'
```

Then update the `pages` array with your visual choices:

```python
# Pattern for any XY chart:
xy_vc(x, y, width, height, visual_type, x_column, y_column, aggregation_fn, title)

# Pattern for any KPI card:
card_vc(x, y, width, height, column, aggregation_fn, title)

# Aggregation functions: 0=Sum, 1=Avg, 2=Min, 3=Max
```

### Common visual recipes

```python
# Sales over time (line chart)
xy_vc(0, 0, 1280, 400, "lineChart", "order_date", "revenue", 0, "Total Revenue")

# Comparison (bar chart — horizontal)
xy_vc(0, 0, 600, 400, "barChart", "product_name", "sales_qty", 0, "Sales by Product")

# Category breakdown (column chart — vertical)
xy_vc(0, 0, 600, 400, "columnChart", "region", "profit", 0, "Profit by Region")

# Trend area
xy_vc(0, 400, 1280, 320, "areaChart", "date", "website_visitors", 0, "Daily Traffic")

# KPI cards
card_vc(0,   0, 320, 150, "revenue",  0, "Total Revenue")
card_vc(320, 0, 320, 150, "revenue",  3, "Peak Daily Revenue")
card_vc(640, 0, 320, 150, "orders",   4, "Total Orders")
card_vc(960, 0, 320, 150, "profit",   1, "Avg Daily Profit")
```

### Full column naming rules

```
Push Dataset           |  Report/Layout reference
───────────────────────┼─────────────────────────
Table: NVDA_Daily      |  Entity: "NVDA_Daily"  →  From.Name: "n"  →  qname("close") = "NVDA_Daily.close"
Column: close          |  Sum(close)             →  qaname("close", 0) = "Sum(NVDA_Daily.close)"
Column: date           |  date (no agg)          →  qname("date") = "NVDA_Daily.date"
```

---

## 13. Full File Listing

```
PowerBI/
├── NVDA.csv                  # Source data (474,494 rows, minute OHLCV)
├── sample.pbix               # Microsoft sample — used as structural base (9.7 MB)
├── NVDA_Report.pbix          # Generated report (9.7 MB — same base + our layout)
├── push_to_powerbi.js        # Node.js: aggregates CSV and creates push dataset
├── create_report.py          # Python: builds .pbix and imports report
├── schema.json               # Temp file: push dataset schema (auto-generated)
├── batch.json                # Temp file: row batch (auto-generated)
└── PowerBI-CLI.md            # This file
```

### Key IDs from this project

```
Workspace ID : 03be80ba-1c4e-4b78-ab77-7943b95bf6eb
Dataset  ID  : 8939c304-3201-4325-9c05-26eb53e519af
Report   ID  : a23b2585-0919-4e88-a4b5-3d7658da557d
```

### Power BI API base URL

```
https://api.powerbi.com/v1.0/myorg/
```

### Key API endpoints used

```
GET    /groups                                              → list workspaces
POST   /groups                                             → create workspace (via pbicli only)
POST   /groups/{wid}/datasets                              → create push dataset
POST   /groups/{wid}/datasets/{did}/tables/{tbl}/rows      → push rows
POST   /groups/{wid}/imports?datasetDisplayName=X          → import .pbix
GET    /groups/{wid}/imports/{iid}                         → poll import status
POST   /groups/{wid}/reports/{rid}/Rebind                  → rebind to dataset
DELETE /groups/{wid}/datasets/{did}                        → delete dataset
```

---

*Generated by Claude Code — Sonnet 4.6*
