"""
Creates a full Power BI NVDA report by:
1. Using sample.pbix as a structural base (valid DataModel)
2. Replacing Report/Layout with NVDA-specific visuals
3. Updating Connections to reference our push dataset
4. Importing the modified .pbix
5. Rebinding the report to our push dataset
"""

import zipfile, io, json, os, sys, uuid, time, random
import requests

# ── Config ────────────────────────────────────────────────────────────────────
WORKSPACE_ID = 'YOUR_WORKSPACE_ID'
DATASET_ID   = 'YOUR_DATASET_ID'
REPORT_NAME  = 'NVDA Analysis'
TABLE        = 'NVDA_Daily'
SAMPLE_PBIX  = os.path.join(os.path.dirname(__file__), 'sample.pbix')
OUT_PBIX     = os.path.join(os.path.dirname(__file__), 'NVDA_Report.pbix')
API          = 'https://api.powerbi.com/v1.0/myorg'

_token_file = os.path.join(os.path.expanduser('~'), '.powerbi-cli', 'accessTokens.json')
TOKEN   = json.load(open(_token_file))['powerbi']['accessToken']
HEADERS = {'Authorization': f'Bearer {TOKEN}', 'Content-Type': 'application/json'}

def utf16(text):
    if isinstance(text, (dict, list)):
        text = json.dumps(text, ensure_ascii=False)
    return text.encode('utf-16-le')

# ── Visual helpers ────────────────────────────────────────────────────────────
SRC = lambda: {"SourceRef": {"Source": "n"}}
COL = lambda p: {"Column": {"Expression": SRC(), "Property": p}}
AGG = lambda p, fn=0: {"Aggregation": {"Expression": COL(p), "Function": fn}}

AGGNAMES = ['Sum', 'Avg', 'Min', 'Max']
qname  = lambda p:     f"{TABLE}.{p}"
qaname = lambda p, fn: f"{AGGNAMES[fn]}({TABLE}.{p})"

def proto_xy(x_col, y_col, y_fn):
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
    return {
        "Version": 2,
        "From": [{"Name": "n", "Entity": TABLE, "Type": 0}],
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

_z = 0
def next_z():
    global _z; _z += 1000; return _z

def title_obj(text):
    return {"title": [{"properties": {
        "show": {"expr": {"Literal": {"Value": "true"}}},
        "text": {"expr": {"Literal": {"Value": f"'{text}'"}}},
        "fontSize": {"expr": {"Literal": {"Value": "'12'"}}},
    }}]}

def xy_vc(x, y, w, h, vtype, x_col, y_col, y_fn, title):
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
    return {"id": random.randint(10**8, 2*10**9), "x": x, "y": y, "z": z, "width": w, "height": h,
            "config": json.dumps(cfg), "query": make_query(proto),
            "queryHash": str(random.randint(100000, 999999)), "dataTransforms": "{}", "filters": "[]"}

def card_vc(x, y, w, h, col, fn, title):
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
    return {"id": random.randint(10**8, 2*10**9), "x": x, "y": y, "z": z, "width": w, "height": h,
            "config": json.dumps(cfg), "query": make_query(proto, is_card=True),
            "queryHash": str(random.randint(100000, 999999)), "dataTransforms": "{}", "filters": "[]"}

# ── Build report layout ───────────────────────────────────────────────────────
W, H = 1280, 720
CW = W // 4

def mk_page(pid, name, display, ordinal, visuals):
    return {"id": pid, "name": name, "displayName": display,
            "filters": "[]", "ordinal": ordinal, "width": W, "height": H,
            "config": json.dumps({"relationships": [], "objects": {}}),
            "visualContainers": visuals}

pages = [
    mk_page(0, "ReportSection1", "Price Overview", 0, [
        xy_vc(0,   0, W, 340, "lineChart",  "date", "close",  0, "NVDA Daily Close Price ($)"),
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

# ── Modify sample.pbix ────────────────────────────────────────────────────────
print("Reading sample.pbix and injecting NVDA layout...")

connections_new = json.dumps({
    "Version": 3,
    "RemoteArtifacts": [{"DatasetId": DATASET_ID, "ReportId": str(uuid.uuid4())}]
}).encode('utf-8')

metadata_new = utf16({
    "Version": 5,
    "AutoCreatedRelationships": [],
    "FileDescription": "NVDA Stock Analysis Report",
    "CreatedFrom": "Cloud",
    "CreatedFromRelease": "2022.11"
})

pbix_buf = io.BytesIO()
with zipfile.ZipFile(SAMPLE_PBIX, 'r') as src_zip:
    with zipfile.ZipFile(pbix_buf, 'w', zipfile.ZIP_DEFLATED) as dst_zip:
        for item in src_zip.infolist():
            if item.filename == 'Report/Layout':
                dst_zip.writestr(item, utf16(layout))
                print(f"  Replaced Report/Layout ({len(utf16(layout)):,} bytes)")
            elif item.filename == 'Connections':
                dst_zip.writestr(item, connections_new)
                print(f"  Replaced Connections -> DatasetId={DATASET_ID}")
            elif item.filename == 'Metadata':
                dst_zip.writestr(item, metadata_new)
                print(f"  Replaced Metadata")
            else:
                dst_zip.writestr(item, src_zip.read(item.filename))

pbix_data = pbix_buf.getvalue()
with open(OUT_PBIX, 'wb') as f:
    f.write(pbix_data)
print(f"  Saved: {OUT_PBIX} ({len(pbix_data):,} bytes)")

# ── Import to Power BI ────────────────────────────────────────────────────────
print(f"\nImporting '{REPORT_NAME}' to workspace 'test'...")
r = requests.post(
    f"{API}/groups/{WORKSPACE_ID}/imports?datasetDisplayName={REPORT_NAME}&nameConflict=Abort",
    headers={'Authorization': f'Bearer {TOKEN}'},
    files={'file': ('NVDA_Report.pbix', pbix_data, 'application/octet-stream')}
)

if r.status_code not in (200, 202):
    print(f"Import failed ({r.status_code}): {r.text}")
    sys.exit(1)

import_id = r.json().get('id')
print(f"  Import ID: {import_id}")

for _ in range(30):
    time.sleep(4)
    r2 = requests.get(f"{API}/groups/{WORKSPACE_ID}/imports/{import_id}", headers=HEADERS)
    state = r2.json().get('importState', '')
    print(f"  Status: {state}")
    if state == 'Succeeded':
        break
    if state == 'Failed':
        print("Import failed:", r2.text)
        sys.exit(1)

result   = r2.json()
reports  = result.get('reports', [])
datasets = result.get('datasets', [])

if not reports:
    print("No report in result:", json.dumps(result, indent=2)[:500])
    sys.exit(1)

report_id       = reports[0]['id']
temp_dataset_id = datasets[0]['id'] if datasets else None
print(f"  Report   : {report_id}")
print(f"  Temp DS  : {temp_dataset_id or 'none'}")

# ── Rebind report to our push dataset ────────────────────────────────────────
if temp_dataset_id != DATASET_ID:
    print("\nRebinding report to NVDA push dataset...")
    r3 = requests.post(
        f"{API}/groups/{WORKSPACE_ID}/reports/{report_id}/Rebind",
        headers=HEADERS, json={"datasetId": DATASET_ID}
    )
    print(f"  Rebind: {r3.status_code} {r3.text[:200]}")

# ── Clean up temp dataset ─────────────────────────────────────────────────────
if temp_dataset_id and temp_dataset_id != DATASET_ID:
    print(f"\nDeleting temp dataset {temp_dataset_id}...")
    r4 = requests.delete(f"{API}/groups/{WORKSPACE_ID}/datasets/{temp_dataset_id}", headers=HEADERS)
    print(f"  Deleted: {r4.status_code}")

print("\n" + "="*55)
print(f"DONE! '{REPORT_NAME}' is live in workspace 'test'")
print("\nPages:")
print("  1. Price Overview       - Close price line + Volume bar")
print("  2. Returns & Volatility - Daily % return + Price range")
print("  3. Summary              - 4 KPI cards + Full history")
print(f"\nLink: https://app.powerbi.com/groups/{WORKSPACE_ID}")
