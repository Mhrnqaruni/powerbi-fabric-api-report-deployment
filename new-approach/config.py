# ─────────────────────────────────────────────────────────────────────────────
# config.py  — single place to change IDs / names for this project
# ─────────────────────────────────────────────────────────────────────────────

import os

# ── Power BI / Fabric workspace ───────────────────────────────────────────────
WORKSPACE_ID = 'YOUR_WORKSPACE_ID'

# ── Push dataset (set automatically by push_data.py, or paste manually) ───────
# If you already have a push dataset from a previous run, paste its ID here.
# Leave as None to always create a new one when running push_data.py.
DATASET_ID = 'YOUR_DATASET_ID'

# ── Names ─────────────────────────────────────────────────────────────────────
DATASET_NAME = 'NVDA Stock Data'
TABLE_NAME   = 'NVDA_Daily'
REPORT_NAME  = 'NVDA Analysis (New Approach)'

# ── Local paths ───────────────────────────────────────────────────────────────
HERE     = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, 'NVDA.csv')

# ── API base URLs ─────────────────────────────────────────────────────────────
PBI_API    = 'https://api.powerbi.com/v1.0/myorg'   # legacy – used for push dataset
FABRIC_API = 'https://api.fabric.microsoft.com/v1'  # new – used for report definition
