#!/usr/bin/env python3
"""Generate redistributable synthetic data, a self-contained TMSL model and enhanced PBIR.

This is original demonstration content, not exchange data or a Desktop-exported artifact.
Use --check in CI to prove that committed examples match the deterministic generator.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
from datetime import date, timedelta
from pathlib import Path

BASE = "https://developer.microsoft.com/json-schemas/fabric/item/report/"
SEED = 20260910
COUNT = 120


def pretty(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()


def generate_files() -> dict[str, bytes]:
    rng = random.Random(SEED)
    rows = []
    day = date(2025, 1, 6)
    previous = 10000
    while len(rows) < COUNT:
        if day.weekday() < 5:
            opening = max(500, previous + rng.randint(-75, 75))
            closing = max(500, opening + rng.randint(-150, 150))
            high = max(opening, closing) + rng.randint(0, 100)
            low = max(1, min(opening, closing) - rng.randint(0, 100))
            rows.append({"Date": day.isoformat(), "Open": opening / 100, "High": high / 100,
                         "Low": low / 100, "Close": closing / 100,
                         "Volume": rng.randint(100000, 1000000),
                         "Return": round((closing - previous) / previous, 8) if rows else None,
                         "Range": (high - low) / 100})
            previous = closing
        day += timedelta(days=1)
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    csv_data = text.getvalue().encode()
    files = {"data/synthetic_ohlcv.csv": csv_data}
    columns = {"Date": "dateTime", "Open": "double", "High": "double", "Low": "double",
               "Close": "double", "Volume": "int64", "Return": "double", "Range": "double"}
    measures = {
        "Daily Close": ("MAX('Prices'[Close])", "0.00"),
        "Daily Volume": ("SUM('Prices'[Volume])", "#,0"),
        "Daily Return": ("MAX('Prices'[Return])", "0.00%"),
        "Daily Range": ("MAX('Prices'[Range])", "0.00"),
        "Highest Close in Sample": ("MAX('Prices'[Close])", "0.00"),
        "Lowest Close in Sample": ("MIN('Prices'[Close])", "0.00"),
        "Best Daily Return": ("MAX('Prices'[Return])", "0.00%"),
        "Worst Daily Return": ("MIN('Prices'[Return])", "0.00%"),
    }
    contract = {"version": 1, "tables": {"Prices": {"columns": columns, "measures": list(measures)}}}
    files["model-contract.json"] = pretty(contract)
    literals = []
    for row in rows:
        y, m, d = map(int, row["Date"].split("-"))
        values = [f"#date({y}, {m}, {d})"] + ["null" if row[k] is None else str(row[k]) for k in list(columns)[1:]]
        literals.append("    {" + ", ".join(values) + "}")
    expression = "#table(type table [Date = date, Open = number, High = number, Low = number, Close = number, Volume = Int64.Type, Return = nullable number, Range = number], {\n" + ",\n".join(literals) + "\n})"
    model = {"compatibilityLevel": 1702, "model": {
        "culture": "en-US", "sourceQueryCulture": "en-US", "defaultPowerBIDataSourceVersion": "powerBI_V3",
        "tables": [{"name": "Prices", "columns": [
            {"name": name, "dataType": kind, "sourceColumn": name, "summarizeBy": "none"}
            for name, kind in columns.items()],
            "measures": [{"name": name, "expression": item[0], "formatString": item[1]} for name, item in measures.items()],
            "partitions": [{"name": "SyntheticData", "mode": "import", "source": {"type": "m", "expression": expression}}]}]}}
    files["Synthetic.SemanticModel/model.bim"] = pretty(model)
    files["Synthetic.SemanticModel/definition.pbism"] = pretty({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.0", "settings": {"qnaEnabled": False}})
    files["Synthetic.pbip"] = pretty({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": "Synthetic.Report"}}],
        "settings": {"enableAutoRecovery": True}})
    root = "Synthetic.Report/"
    files[root + "definition.pbir"] = pretty({"$schema": BASE + "definitionProperties/2.0.0/schema.json", "version": "4.0",
                                             "datasetReference": {"byPath": {"path": "../Synthetic.SemanticModel"}}})
    files[root + "definition/version.json"] = pretty({"$schema": BASE + "definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    versions = {"visual": "2.0.0", "page": "2.0.0", "report": "3.1.0"}
    files[root + "definition/report.json"] = pretty({
        "$schema": BASE + "definition/report/3.1.0/schema.json",
        "themeCollection": {"baseTheme": {"name": "CY25SU12", "reportVersionAtImport": versions, "type": "SharedResources"},
                            "customTheme": {"name": "DemoTheme", "reportVersionAtImport": versions, "type": "RegisteredResources"}},
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources",
                                 "items": [{"name": "CY25SU12", "path": "BaseThemes/CY25SU12.json", "type": "BaseTheme"}]},
                                {"name": "RegisteredResources", "type": "RegisteredResources",
                              "items": [{"name": "DemoTheme", "path": "DemoTheme.json", "type": "CustomTheme"}]}],
        "settings": {"useEnhancedTooltips": True, "defaultFilterActionIsDataFilter": True,
                     "isPersistentUserStateDisabled": True}})
    files[root + "StaticResources/RegisteredResources/DemoTheme.json"] = pretty({
        "name": "Synthetic deployment demo", "dataColors": ["#2563EB", "#F59E0B", "#059669", "#7C3AED"],
        "background": "#FFFFFF", "foreground": "#172B4D", "tableAccent": "#2563EB"})
    page_names = ["price_overview", "returns_range", "sample_summary"]
    files[root + "definition/pages/pages.json"] = pretty({"$schema": BASE + "definition/pagesMetadata/1.0.0/schema.json",
                                                          "pageOrder": page_names, "activePageName": page_names[0]})
    def field(name: str, measure: bool = True) -> dict:
        return {"Measure" if measure else "Column": {"Expression": {"SourceRef": {"Entity": "Prices"}}, "Property": name}}
    def projection(name: str, measure: bool = True) -> dict:
        return {"field": field(name, measure), "queryRef": "Prices." + name, "nativeQueryRef": name}
    def visual(identifier: str, kind: str, measure: str, title: str, x: int, y: int, width: int, height: int, order: int) -> dict:
        card = kind == "card"
        query_state = {"Values": {"projections": [projection(measure)]}} if card else {
            "Category": {"projections": [{**projection("Date", False), "active": True}]},
            "Y": {"projections": [projection(measure)]}}
        query = {"queryState": query_state}
        if not card:
            query["sortDefinition"] = {"sort": [{"field": field("Date", False), "direction": "Ascending"}]}
        def literal(text: str) -> dict:
            return {"expr": {"Literal": {"Value": text}}}
        container_objects = {
            "title": [{"properties": {
                "show": literal("true"),
                "text": literal("'" + title.replace("'", "''") + "'"),
            }}],
            "general": [{"properties": {
                "altText": literal("'" + title + ". Synthetic demonstration data.'")
            }}],
        }
        return {
            "$schema": BASE + "definition/visualContainer/2.0.0/schema.json",
            "name": identifier,
            "position": {"x": x, "y": y, "z": order, "width": width, "height": height, "tabOrder": order},
            "visual": {"visualType": kind, "query": query, "drillFilterOtherVisuals": True,
                       "visualContainerObjects": container_objects},
        }
    layouts = [
        ("Price overview - synthetic data", [
            visual("close_trend", "lineChart", "Daily Close", "Synthetic daily close", 40, 30, 1200, 300, 0),
            visual("volume_trend", "clusteredColumnChart", "Daily Volume", "Synthetic daily volume", 40, 360, 1200, 320, 1)]),
        ("Returns and range - synthetic data", [
            visual("return_trend", "lineChart", "Daily Return", "Daily close-to-close return", 40, 30, 1200, 300, 0),
            visual("range_trend", "areaChart", "Daily Range", "Daily high-low range (not a volatility estimate)", 40, 360, 1200, 320, 1)]),
        ("Sample summary - not market data", [
            visual("highest_close", "card", "Highest Close in Sample", "Highest sample close", 40, 30, 280, 170, 0),
            visual("lowest_close", "card", "Lowest Close in Sample", "Lowest sample close", 345, 30, 280, 170, 1),
            visual("best_return", "card", "Best Daily Return", "Best daily return", 650, 30, 280, 170, 2),
            visual("worst_return", "card", "Worst Daily Return", "Worst daily return", 955, 30, 285, 170, 3),
            visual("summary_trend", "lineChart", "Daily Close", "Synthetic price history - 120 weekdays", 40, 240, 1200, 440, 4)]),
    ]
    for name, (display, visuals) in zip(page_names, layouts):
        folder = root + "definition/pages/" + name + "/"
        files[folder + "page.json"] = pretty({"$schema": BASE + "definition/page/2.0.0/schema.json", "name": name,
                                             "displayName": display, "displayOption": "FitToPage", "width": 1280, "height": 720})
        for item in visuals:
            files[folder + "visuals/" + item["name"] + "/visual.json"] = pretty(item)
    files["data/manifest.json"] = pretty({"license": "MIT", "source": "Original synthetic generator; no market records",
                                         "generator": "scripts/generate_example.py", "seed": SEED, "rows": len(rows),
                                         "sha256": hashlib.sha256(csv_data).hexdigest(), "first_date": rows[0]["Date"], "last_date": rows[-1]["Date"],
                                         "expected": {"highest_close": max(r["Close"] for r in rows), "lowest_close": min(r["Close"] for r in rows),
                                                      "total_volume": sum(r["Volume"] for r in rows)}})
    return files


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "examples")
    args = parser.parse_args()
    mismatches = []
    for name, content in generate_files().items():
        path = args.out / name
        if args.check:
            if not path.exists() or path.read_bytes() != content:
                mismatches.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    if mismatches:
        print("Generated example drift: " + ", ".join(mismatches))
        return 1
    print("Synthetic example matches generator." if args.check else "Generated synthetic PBIP/PBIR example.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
