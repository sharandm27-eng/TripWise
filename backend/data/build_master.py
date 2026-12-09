"""
TripWise Master Attraction Dataset Builder
-------------------------------------------
Reads indian_attractions.xlsx (OLD) and indian_attractions_new.xlsx (NEW),
merges them with deduplication, and writes tripwise_master_attractions.xlsx.

Both source workbooks are left completely unchanged.

Run from the backend/data/ directory:
    python build_master.py
Or from the project root:
    python backend/data/build_master.py
"""

import os
import sys
import math
from pathlib import Path
from datetime import date

import pandas as pd
import numpy as np
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# -----------------------------------------------------------------------
# PATHS
# -----------------------------------------------------------------------

HERE = Path(__file__).resolve().parent

OLD_PATH = HERE / "indian_attractions.xlsx"
NEW_PATH = HERE / "indian_attractions_new.xlsx"
OUT_PATH = HERE / "tripwise_master_attractions.xlsx"
SHEET = "TripWise_Attractions"

# -----------------------------------------------------------------------
# HELPERS
# -----------------------------------------------------------------------

BLANK_VALUES = {"", "nan", "none", "null", "not provided", "not provided in source"}


def norm_str(v) -> str:
    """Return stripped string or '' for null/blank values."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return str(v).strip()


def is_blank(v) -> bool:
    return norm_str(v).lower() in BLANK_VALUES


def composite_key(row) -> str:
    """Normalised state|city|name identity key."""
    return "|".join([
        norm_str(row.get("state", "")).lower(),
        norm_str(row.get("city", "")).lower(),
        norm_str(row.get("attraction_name", "")).lower(),
    ])


def merge_field(v_old, v_new):
    """
    Return the best non-blank value.
    Prefer OLD (canonical source) unless it is blank and NEW has data.
    Never overwrite a valid value with a blank one.
    """
    if is_blank(v_old) and not is_blank(v_new):
        return v_new
    return v_old


def merge_rows(r_old: dict, r_new: dict) -> dict:
    """Merge two rows for the same attraction, preserving all available data."""
    merged = {}
    for col in r_old:
        merged[col] = merge_field(r_old[col], r_new.get(col))
    return merged


# -----------------------------------------------------------------------
# LOAD
# -----------------------------------------------------------------------

print("Loading OLD dataset:", OLD_PATH)
df_old = pd.read_excel(OLD_PATH, sheet_name=SHEET)
df_old.columns = [str(c).strip().lower() for c in df_old.columns]
old_rows = len(df_old)
print(f"  Rows: {old_rows}")

print("Loading NEW dataset:", NEW_PATH)
df_new = pd.read_excel(NEW_PATH, sheet_name=SHEET)
df_new.columns = [str(c).strip().lower() for c in df_new.columns]
new_rows = len(df_new)
print(f"  Rows: {new_rows}")

# -----------------------------------------------------------------------
# VERIFY SCHEMA
# -----------------------------------------------------------------------

old_cols = list(df_old.columns)
new_cols = list(df_new.columns)

if old_cols != new_cols:
    print("WARNING: column sets differ.")
    only_old = set(old_cols) - set(new_cols)
    only_new = set(new_cols) - set(old_cols)
    if only_old:
        print("  Columns only in OLD:", only_old)
    if only_new:
        print("  Columns only in NEW:", only_new)

canonical_cols = old_cols  # OLD is the canonical column order

# -----------------------------------------------------------------------
# BUILD IDENTITY MAPS
# -----------------------------------------------------------------------

old_dict = {}  # composite_key -> row dict
exact_dup_in_old = 0

for _, row in df_old.iterrows():
    key = composite_key(row)
    if key in old_dict:
        exact_dup_in_old += 1
    else:
        old_dict[key] = row.to_dict()

new_dict = {}  # composite_key -> row dict
exact_dup_in_new = 0

for _, row in df_new.iterrows():
    key = composite_key(row)
    if key in new_dict:
        exact_dup_in_new += 1
    else:
        new_dict[key] = row.to_dict()

# -----------------------------------------------------------------------
# MERGE STRATEGY
# -----------------------------------------------------------------------

master = {}          # composite_key -> merged row
only_in_old = []     # keys present only in OLD
only_in_new = []     # keys present only in NEW (new unique attractions)
merged_count = 0     # keys present in both (may have enriched fields)
cell_merges = 0      # individual field improvements made

all_keys = set(old_dict) | set(new_dict)

for key in all_keys:

    if key in old_dict and key in new_dict:
        # Present in both: merge to pick best available data per field.
        r_old = old_dict[key]
        r_new = new_dict[key]
        merged_row = merge_rows(r_old, r_new)
        # Count per-cell improvements.
        for col in canonical_cols:
            if (
                is_blank(r_old.get(col))
                and not is_blank(r_new.get(col))
            ):
                cell_merges += 1
        master[key] = merged_row
        merged_count += 1

    elif key in old_dict:
        master[key] = old_dict[key]
        only_in_old.append(key)

    else:
        # Entirely new record from the new workbook.
        master[key] = new_dict[key]
        only_in_new.append(key)

# -----------------------------------------------------------------------
# ADD PROVENANCE
# -----------------------------------------------------------------------

for key, row in master.items():
    if key in old_dict and key in new_dict:
        row["source_file"] = "both"
    elif key in old_dict:
        row["source_file"] = "indian_attractions.xlsx"
    else:
        row["source_file"] = "indian_attractions_new.xlsx"

# -----------------------------------------------------------------------
# BUILD OUTPUT DATAFRAME
# -----------------------------------------------------------------------

output_cols = canonical_cols + ["source_file"]
records = [
    {col: row.get(col, "") for col in output_cols}
    for row in master.values()
]

df_master = pd.DataFrame(records, columns=output_cols)

# Re-assign fresh sequential IDs (1-based) sorted by state/city/name.
df_master = df_master.sort_values(
    ["state", "city", "attraction_name"],
    key=lambda s: s.str.lower()
).reset_index(drop=True)
df_master["attraction_id"] = df_master.index + 1

# -----------------------------------------------------------------------
# STATISTICS
# -----------------------------------------------------------------------

final_rows = len(df_master)
exact_dups_removed = (old_rows - len(old_dict)) + (new_rows - len(new_dict))
new_unique = len(only_in_new)
merged_records = merged_count

print()
print("=== MERGE SUMMARY ===")
print(f"  OLD rows (before dedup):        {old_rows}")
print(f"  NEW rows (before dedup):        {new_rows}")
print(f"  Exact duplicates removed:       {exact_dups_removed}")
print(f"  Records in both (merged):       {merged_records}")
print(f"  Field-level improvements:       {cell_merges}")
print(f"  Unique new attractions added:   {new_unique}")
print(f"  Final master row count:         {final_rows}")
print(f"  States:                         {df_master['state'].nunique()}")
print(f"  Cities:                         {df_master['city'].nunique()}")

# Key missing value counts
key_fields = [
    "attraction_name", "state", "city",
    "google_rating", "entrance_fee_inr",
    "description", "latitude", "companion_suitability", "weekly_off_day"
]
print()
print("=== MISSING VALUES (key fields) ===")
for col in key_fields:
    if col in df_master.columns:
        n = df_master[col].apply(lambda v: is_blank(str(v))).sum()
        print(f"  {col}: {n} empty")

# -----------------------------------------------------------------------
# WRITE EXCEL
# -----------------------------------------------------------------------

print()
print(f"Writing master file: {OUT_PATH}")

with pd.ExcelWriter(OUT_PATH, engine="openpyxl") as writer:

    # -------------------------------------------------------------------
    # Sheet 1: TripWise_Attractions (canonical data)
    # -------------------------------------------------------------------
    df_master.to_excel(
        writer,
        sheet_name="TripWise_Attractions",
        index=False
    )

    # -------------------------------------------------------------------
    # Sheet 2: Data_Quality
    # -------------------------------------------------------------------
    quality_rows = [
        ["Metric", "Value", "Notes"],
        ["OLD source file", "indian_attractions.xlsx", "Existing dataset"],
        ["NEW source file", "indian_attractions_new.xlsx", "Uploaded dataset"],
        ["OLD rows (raw)", old_rows, "Rows in source TripWise_Attractions sheet"],
        ["NEW rows (raw)", new_rows, "Rows in source TripWise_Attractions sheet"],
        ["Exact duplicates removed", exact_dups_removed,
         "Rows sharing state+city+attraction_name key within same file"],
        ["Records present in both sources", merged_records,
         "Merged; best available field values preserved"],
        ["Field-level improvements from merge", cell_merges,
         "Fields filled from NEW where OLD was blank"],
        ["Unique new attractions added from NEW", new_unique,
         "Keys present in NEW only"],
        ["Final master row count", final_rows, "Unique attractions in master"],
        ["Unique states", int(df_master["state"].nunique()), ""],
        ["Unique cities", int(df_master["city"].nunique()), ""],
        ["Missing descriptions", int(df_master["description"].apply(lambda v: is_blank(str(v))).sum()),
         "Will be shown as 'Description not available' in UI"],
        ["Missing coordinates (latitude)", int(df_master["latitude"].apply(lambda v: is_blank(str(v))).sum()),
         "GPS coordinates not in source data"],
        ["Missing weekly_off_day", int(df_master["weekly_off_day"].apply(lambda v: is_blank(str(v))).sum()),
         "Treated as 'open all days' by the backend filter"],
        ["Build date", str(date.today()), ""],
    ]
    df_quality = pd.DataFrame(quality_rows[1:], columns=quality_rows[0])
    df_quality.to_excel(writer, sheet_name="Data_Quality", index=False)

    # -------------------------------------------------------------------
    # Sheet 3: Data_Dictionary
    # -------------------------------------------------------------------
    dict_rows = [
        ["Column", "Type", "Description"],
        ["attraction_id", "Integer", "Auto-assigned sequential ID (1-based, sorted by state/city/name)"],
        ["zone", "String", "Geographic zone (Northern, Southern, Eastern, Western, Central, North Eastern)"],
        ["state", "String", "Indian state or union territory"],
        ["city", "String", "City or district where the attraction is located"],
        ["attraction_name", "String", "Official name of the attraction"],
        ["attraction_type", "String", "Category (Temple, Fort, Museum, Beach, National Park, etc.)"],
        ["establishment_year", "Integer", "Year of establishment or construction (negative = BCE)"],
        ["establishment_era", "String", "CE or BCE"],
        ["visiting_duration_hours", "Float", "Recommended visit duration in hours"],
        ["google_rating", "Float", "Google Maps rating (0-5 scale)"],
        ["entrance_fee_inr", "Float", "Entrance fee per person in Indian Rupees (0 = free)"],
        ["airport_within_50km", "String", "Yes/No — whether a major airport is within 50 km"],
        ["weekly_off_day", "String", "Day of the week the attraction is closed (empty = unknown)"],
        ["significance", "String", "Classification of significance (Religious, Historical, Natural, etc.)"],
        ["dslr_allowed", "String", "Yes/No — whether DSLR photography is permitted"],
        ["google_reviews_lakhs", "Float", "Number of Google reviews in lakhs (1 lakh = 100,000)"],
        ["best_visit_time", "String", "Best time of day to visit (Morning, Afternoon, Evening, All)"],
        ["weekly_off_status", "String", "Whether the weekly-off day is confirmed in source data"],
        ["derived_interest_tags", "String", "Comma-separated interest tags for filtering (e.g. Temples, Nature)"],
        ["companion_suitability", "String", "Suitable travel companion types (Friends, Family, Couple, Solo, All)"],
        ["description", "String", "Free-text description of the attraction (may be empty)"],
        ["latitude", "Float", "GPS latitude (may be empty)"],
        ["longitude", "Float", "GPS longitude (may be empty)"],
        ["seasonal_suitability", "String", "Best travel season (may be empty)"],
        ["date_filter_rule", "String", "Backend filtering rule for weekly-off logic"],
        ["data_enrichment_status", "String", "Indicates which fields still need enrichment"],
        ["source_file", "String", "Provenance: which source file supplied this record"],
    ]
    df_dict = pd.DataFrame(dict_rows[1:], columns=dict_rows[0])
    df_dict.to_excel(writer, sheet_name="Data_Dictionary", index=False)

    # -------------------------------------------------------------------
    # Sheet 4: Provenance (which records came from where)
    # -------------------------------------------------------------------
    df_prov = df_master[["attraction_id", "state", "city", "attraction_name", "source_file"]].copy()
    df_prov.to_excel(writer, sheet_name="Provenance", index=False)

print(f"Master file written successfully: {OUT_PATH}")
print(f"  Sheets: TripWise_Attractions, Data_Quality, Data_Dictionary, Provenance")
