"""
deploy_report.py  — Step 2
Builds a PBIR-format report definition and deploys it via the Fabric REST API.

No .pbix surgery. No ZIP. No binary DataModel. No UTF-16 encoding tricks.
Just JSON files sent as base64 to the official Fabric API.

Run:  py -3 deploy_report.py

What it does:
  1. Builds the report layout (3 pages, 9 visuals) as plain JSON
  2. Writes definition.pbir + report.json + .platform to ./report/
  3. Gets an auth token (tries Azure CLI → falls back to pbicli)
  4. Checks if the report already exists in the workspace
  5. Creates it (or updates it if it already exists)
  6. Handles async 202 responses by polling
  7. Prints the live report URL
"""

import base64, json, os, sys, uuid, random, time, subprocess
import requests
from config import (
    WORKSPACE_ID, DATASET_ID, TABLE_NAME, REPORT_NAME,
    FABRIC_API, HERE
)

REPORT_DIR = os.path.join(HERE, 'report')

# ══════════════════════════════════════════════════════════════════════════════
# AUTH
# ══════════════════════════════════════════════════════════════════════════════

def get_token():
    """
    Try three token sources in order:
      1. Azure CLI  (az account get-access-token --resource https://api.fabric.microsoft.com)
         Best option — use:  az login --use-device-code
      2. pbicli token  (may work for Report APIs; Power BI and Fabric share backend)
      3. Fail with instructions
    """
    # ── 1. Azure CLI ──────────────────────────────────────────────────────────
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
                print("Auth: Azure CLI token (Fabric scope)  [best]")
                return token
        except Exception:
            continue

    # ── 2. pbicli fallback ────────────────────────────────────────────────────
    token_path = os.path.join(os.path.expanduser('~'), '.powerbi-cli', 'accessTokens.json')
    try:
        token = json.load(open(token_path))['powerbi']['accessToken']
        print("Auth: pbicli token (Power BI scope)  [fallback — may get 401 on Fabric API]")
        print("      If you get 401: install Azure CLI and run: az login --use-device-code")
        return token
    except Exception:
        pass

    print(
        "\nERROR: No auth token found.\n"
        "Option A — Azure CLI (recommended):\n"
        "  1. Install: https://aka.ms/installazurecliwindows\n"
        "  2. Run: az login --use-device-code\n"
        "  3. Re-run this script\n\n"
        "Option B — pbicli (already installed):\n"
        "  Run: pbicli login\n"
        "  (Note: pbicli token may not work with Fabric API)\n"
    )
    sys.exit(1)


TOKEN = get_token()
HEADERS = {'Authorization': f'Bearer {TOKEN}', 'Content-Type': 'application/json'}

# ══════════════════════════════════════════════════════════════════════════════
# REPORT LAYOUT BUILDERS
# (same logic as old approach — but now it's just plain Python dicts, no
#  encoding, no ZIP, no binary DataModel dependency)
# ══════════════════════════════════════════════════════════════════════════════

T  = TABLE_NAME
SRC = lambda: {"SourceRef": {"Source": "n"}}
COL = lambda p: {"Column": {"Expression": SRC(), "Property": p}}
AGG = lambda p, fn: {"Aggregation": {"Expression": COL(p), "Function": fn}}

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
        "config":         json.dumps(cfg),
        "query":          make_query(proto),
        "queryHash":      str(random.randint(100000, 999999)),
        "dataTransforms": "{}",
        "filters":        "[]"
    }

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
    return {
        "id": random.randint(10**8, 2*10**9),
        "x": x, "y": y, "z": z, "width": w, "height": h,
        "config":         json.dumps(cfg),
        "query":          make_query(proto, is_card=True),
        "queryHash":      str(random.randint(100000, 999999)),
        "dataTransforms": "{}",
        "filters":        "[]"
    }

# ── Build 3-page layout ───────────────────────────────────────────────────────
W, H = 1280, 720
CW   = W // 4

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

# report.json — the full report definition in PBIR-Legacy format
# This is just plain UTF-8 JSON — no encoding tricks, no ZIP, no DataModel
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
# BUILD PBIR DEFINITION FILES
# ══════════════════════════════════════════════════════════════════════════════

# definition.pbir — binds report to the push dataset by its semantic model ID
# byConnection + semanticmodelid is the only format that works via REST API
# (byPath only works in Power BI Desktop local files)
definition_pbir = {
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
    "version": "4.0",
    "datasetReference": {
        "byConnection": {
            "connectionString": f"semanticmodelid={DATASET_ID}"
        }
    }
}

# .platform — Fabric item metadata
platform = {
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
    "metadata": {
        "type": "Report",
        "displayName": REPORT_NAME
    },
    "config": {
        "version": "2.0",
        "logicalId": "f2a9c3d1-7e4b-4f85-9c12-8b3a5e6d1f07"
    }
}

# ── Save definition files to report/ folder (for inspection/versioning) ───────
os.makedirs(REPORT_DIR, exist_ok=True)

report_json_path    = os.path.join(REPORT_DIR, 'report.json')
definition_pbir_path = os.path.join(REPORT_DIR, 'definition.pbir')

with open(report_json_path,     'w', encoding='utf-8') as f:
    json.dump(report_json,     f, indent=2)
with open(definition_pbir_path, 'w', encoding='utf-8') as f:
    json.dump(definition_pbir, f, indent=2)

print(f"\nBuilt PBIR definition files:")
print(f"  {definition_pbir_path}")
print(f"  {report_json_path}")
print(f"  {os.path.join(REPORT_DIR, '.platform')}  (static)")

# ── Encode files as base64 for Fabric API ─────────────────────────────────────
def b64(path):
    with open(path, 'rb') as f:
        return base64.b64encode(f.read()).decode('ascii')

parts = [
    {"path": "definition.pbir", "payload": b64(definition_pbir_path),          "payloadType": "InlineBase64"},
    {"path": "report.json",     "payload": b64(report_json_path),               "payloadType": "InlineBase64"},
    {"path": ".platform",       "payload": b64(os.path.join(REPORT_DIR, '.platform')), "payloadType": "InlineBase64"},
]

print(f"\nEncoded {len(parts)} parts:")
for p in parts:
    print(f"  {p['path']:25s}  {len(p['payload'])} bytes (base64)")

# ══════════════════════════════════════════════════════════════════════════════
# FABRIC API HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def poll_lro(operation_id):
    """Poll a long-running operation until Succeeded or Failed."""
    url = f"{FABRIC_API}/operations/{operation_id}"
    for i in range(60):
        time.sleep(3)
        r = requests.get(url, headers=HEADERS)
        if r.status_code == 200:
            body = r.json()
            status = body.get('status', '')
            pct    = body.get('percentComplete', '')
            print(f"\r  Polling LRO: {status} {pct}%   ", end='', flush=True)
            if status == 'Succeeded':
                print()
                return True
            if status == 'Failed':
                print()
                err = body.get('error', {})
                print(f"  LRO failed: {err}")
                return False
        else:
            print(f"\r  Poll {i}: HTTP {r.status_code}", end='', flush=True)
    print("\nTimeout waiting for LRO.")
    return False

def handle_response(r, label):
    """Handle 200 / 201 (sync success) or 202 (async LRO)."""
    if r.status_code in (200, 201):
        print(f"  {label}: OK ({r.status_code})")
        return r.json() if r.text else {}
    if r.status_code == 202:
        op_id = r.headers.get('x-ms-operation-id') or r.headers.get('Operation-Id')
        print(f"  {label}: 202 Accepted (async) — operation {op_id}")
        if op_id:
            ok = poll_lro(op_id)
            if not ok:
                sys.exit(1)
            # Get operation result
            rr = requests.get(f"{FABRIC_API}/operations/{op_id}/result", headers=HEADERS)
            return rr.json() if rr.status_code == 200 else {}
        return {}
    print(f"  {label}: FAILED ({r.status_code})")
    print(f"  Response: {r.text[:500]}")
    sys.exit(1)

# ══════════════════════════════════════════════════════════════════════════════
# FIND EXISTING REPORT (to update) OR CREATE NEW
# ══════════════════════════════════════════════════════════════════════════════

print(f"\nLooking for existing report '{REPORT_NAME}' in workspace ...")
r = requests.get(
    f"{FABRIC_API}/workspaces/{WORKSPACE_ID}/items?type=Report",
    headers=HEADERS
)

existing_id = None
if r.status_code == 200:
    items = r.json().get('value', [])
    for item in items:
        if item.get('displayName') == REPORT_NAME:
            existing_id = item['id']
            break
elif r.status_code == 401:
    print("  401 Unauthorized — Fabric API rejected the token.")
    print("  The pbicli token works only with api.powerbi.com, not api.fabric.microsoft.com.")
    print("\n  FIX: Install Azure CLI, then run:")
    print("    az login --use-device-code")
    print("    py -3 deploy_report.py")
    sys.exit(1)
else:
    print(f"  Could not list items: {r.status_code} {r.text[:300]}")
    print("  Will attempt to create the report anyway ...")

# ── Create or update ──────────────────────────────────────────────────────────
body = {"definition": {"parts": parts}}

if existing_id:
    print(f"  Found: {existing_id} — updating ...")
    r = requests.post(
        f"{FABRIC_API}/workspaces/{WORKSPACE_ID}/reports/{existing_id}/updateDefinition?updateMetadata=true",
        headers=HEADERS, json=body
    )
    handle_response(r, "updateDefinition")
    report_id = existing_id
else:
    print(f"  Not found — creating new report ...")
    body['displayName'] = REPORT_NAME
    r = requests.post(
        f"{FABRIC_API}/workspaces/{WORKSPACE_ID}/reports",
        headers=HEADERS, json=body
    )
    result = handle_response(r, "createReport")
    report_id = result.get('id') if result else None

# ══════════════════════════════════════════════════════════════════════════════
# DONE
# ══════════════════════════════════════════════════════════════════════════════

print()
print("=" * 60)
print(f"Report deployed: {REPORT_NAME}")
if report_id:
    print(f"Report ID:  {report_id}")
print(f"Workspace:  https://app.powerbi.com/groups/{WORKSPACE_ID}")
print("=" * 60)
print()
print("Key differences from the old approach:")
print("  - No sample.pbix needed")
print("  - No ZIP / DataModel binary")
print("  - No UTF-16 LE encoding")
print("  - No import endpoint — used Fabric REST API v1")
print("  - report.json + definition.pbir are plain UTF-8 JSON in report/")
