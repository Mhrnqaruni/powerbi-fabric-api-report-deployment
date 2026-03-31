"""
push_data.py  — Step 1
Reads NVDA.csv, aggregates to daily OHLCV, and pushes to a Power BI push dataset.

Run:  py -3 push_data.py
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

# ── Read + aggregate CSV to daily OHLCV ───────────────────────────────────────
print(f"Reading {CSV_PATH} ...")
daily_map = {}
with open(CSV_PATH, newline='', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    for row in reader:
        date = row['datetime'].split(' ')[0]
        o = float(row['open'])
        h = float(row['high'])
        l = float(row['low'])
        c = float(row['close'])
        v = int(row['volume'])
        if date not in daily_map:
            daily_map[date] = {'date': date, 'open': o, 'high': h, 'low': l, 'close': c, 'volume': v}
        else:
            d = daily_map[date]
            d['high']   = max(d['high'], h)
            d['low']    = min(d['low'],  l)
            d['close']  = c
            d['volume'] += v

daily = sorted(daily_map.values(), key=lambda x: x['date'])
print(f"  Aggregated: {len(daily)} trading days  ({daily[0]['date']} → {daily[-1]['date']})")

# Enrich rows
rows = []
for i, d in enumerate(daily):
    prev = daily[i - 1] if i > 0 else None
    rows.append({
        'date':             d['date'] + 'T00:00:00Z',
        'open':             round(d['open'],  4),
        'high':             round(d['high'],  4),
        'low':              round(d['low'],   4),
        'close':            round(d['close'], 4),
        'volume':           d['volume'],
        'price_change':     round(d['close'] - prev['close'], 4) if prev else 0,
        'price_change_pct': round((d['close'] - prev['close']) / prev['close'] * 100, 4) if prev else 0,
        'daily_range':      round(d['high'] - d['low'], 4),
    })

# ── Create or reuse dataset ───────────────────────────────────────────────────
dataset_id = DATASET_ID

if not dataset_id:
    print(f"\nCreating push dataset '{DATASET_NAME}' ...")
    schema = {
        'name': DATASET_NAME,
        'defaultMode': 'Push',
        'tables': [{
            'name': TABLE_NAME,
            'columns': [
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
    r = requests.post(f"{PBI_API}/groups/{WORKSPACE_ID}/datasets", headers=HEADERS, json=schema)
    if r.status_code not in (200, 201):
        print(f"  FAILED ({r.status_code}): {r.text}")
        sys.exit(1)
    dataset_id = r.json()['id']
    print(f"  Dataset ID: {dataset_id}")
    print(f"\n  >>> Paste this ID into config.py  DATASET_ID = '{dataset_id}'  <<<\n")
else:
    print(f"\nReusing existing dataset: {dataset_id}")
    # Clear existing rows before pushing fresh data
    r = requests.delete(
        f"{PBI_API}/groups/{WORKSPACE_ID}/datasets/{dataset_id}/tables/{TABLE_NAME}/rows",
        headers=HEADERS
    )
    print(f"  Cleared old rows: {r.status_code}")

# ── Push rows in batches of 1000 ──────────────────────────────────────────────
print(f"Pushing {len(rows)} rows ...")
BATCH = 1000
for i in range(0, len(rows), BATCH):
    batch = rows[i:i + BATCH]
    r = requests.post(
        f"{PBI_API}/groups/{WORKSPACE_ID}/datasets/{dataset_id}/tables/{TABLE_NAME}/rows",
        headers=HEADERS,
        json={'rows': batch}
    )
    if r.status_code not in (200, 201):
        print(f"  FAILED at row {i} ({r.status_code}): {r.text[:300]}")
        sys.exit(1)
    print(f"\r  Pushed {min(i + BATCH, len(rows))}/{len(rows)}", end='', flush=True)

print(f"\n\nDone. Dataset ready: {dataset_id}")
print(f"Next step: py -3 deploy_report.py")
