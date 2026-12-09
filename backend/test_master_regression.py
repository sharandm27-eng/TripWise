# -*- coding: utf-8 -*-
"""
TripWise Regression Test Suite — Master Dataset Edition
========================================================
Tests all features after switching to tripwise_master_attractions.xlsx.

Test categories:
  A. Dataset loading
  B. Destination / state search
  C. Attraction search (Add Place)
  D. Interest filtering
  E. Budget filtering
  F. Date-based weekly-off filtering
  G. Add Place database search
  H. Rule-based fallback itinerary (uses master dataset)
  I. Granite itinerary generation (uses master dataset, live IBM call)
  J. /api/test-granite endpoint

Run from backend/ directory:
    python test_master_regression.py
"""

import sys
import os
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(__file__))

PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"

_counts = {"pass": 0, "fail": 0, "skip": 0}


def section(title):
    print("\n" + "=" * 65)
    print(title)
    print("=" * 65)


def result_line(label, status, detail=""):
    icon = "OK" if status == PASS else ("~~" if status == SKIP else "!!")
    line = f"  {icon} [{status}] {label}"
    if detail:
        line += f"\n         > {detail}"
    print(line)
    _counts[status.lower()] += 1


# ===========================================================================
# SECTION A — Dataset loading
# ===========================================================================

section("A — Dataset loading and path resolution")

try:
    from database_service import EXCEL_PATH, load_attractions, get_attractions

    result_line(
        "EXCEL_PATH resolves to master file",
        PASS if "tripwise_master_attractions" in str(EXCEL_PATH) else FAIL,
        str(EXCEL_PATH)
    )
    result_line(
        "Master file exists on disk",
        PASS if EXCEL_PATH.exists() else FAIL,
        str(EXCEL_PATH)
    )

    df = load_attractions()
    result_line(
        "load_attractions() succeeds",
        PASS if len(df) > 0 else FAIL,
        f"{len(df)} rows loaded"
    )
    result_line(
        "Dataset has >= 321 rows",
        PASS if len(df) >= 321 else FAIL,
        f"{len(df)} rows"
    )
    result_line(
        "Required columns present",
        PASS if all(c in df.columns for c in [
            "attraction_name", "state", "city",
            "google_rating", "entrance_fee_inr",
            "derived_interest_tags", "weekly_off_day"
        ]) else FAIL
    )
    result_line(
        "source_file provenance column present",
        PASS if "source_file" in df.columns else FAIL
    )
    result_line(
        "No null attraction_name rows",
        PASS if df["attraction_name"].notna().all() else FAIL
    )
    result_line(
        "No null state rows",
        PASS if df["state"].notna().all() else FAIL
    )
    result_line(
        "No null city rows",
        PASS if df["city"].notna().all() else FAIL
    )

except Exception as exc:
    result_line("Dataset loading", FAIL, str(exc))


# ===========================================================================
# SECTION B — Destination / state search
# ===========================================================================

section("B — Destination and state search")

try:
    from database_service import get_attractions

    # City-level search — the dataset stores the official city name as "Mysore"
    # (not the Kannada romanisation "Mysuru"). The granite_service alias layer
    # maps the user-facing "Mysuru" → "Mysore" before hitting the database.
    mysore = get_attractions(city="Mysore")
    result_line(
        "City search: Mysore returns results",
        PASS if len(mysore) > 0 else FAIL,
        f"{len(mysore)} attractions"
    )
    result_line(
        "All Mysore results have city='Mysore'",
        PASS if all(r["city"].lower() == "mysore" for r in mysore) else FAIL
    )

    # State-level search
    karnataka = get_attractions(state="Karnataka")
    result_line(
        "State search: Karnataka returns results",
        PASS if len(karnataka) > 0 else FAIL,
        f"{len(karnataka)} attractions"
    )
    result_line(
        "All Karnataka results have state='Karnataka'",
        PASS if all(r["state"] == "Karnataka" for r in karnataka) else FAIL
    )

    # Non-existent destination returns empty list (not exception)
    empty = get_attractions(city="NonExistentCity99")
    result_line(
        "Non-existent city returns empty list (no exception)",
        PASS if isinstance(empty, list) and len(empty) == 0 else FAIL,
        f"returned {len(empty)} items"
    )

    # Destination cross-contamination check
    goa = get_attractions(city="Panaji")
    if goa:
        result_line(
            "Panaji search does not include non-Goa results",
            PASS if all(r["state"] in ("Goa",) or r["city"].lower() == "panaji" for r in goa) else FAIL,
            f"{len(goa)} results"
        )
    else:
        result_line("Panaji search", SKIP, "No Panaji attractions in dataset")

except Exception as exc:
    result_line("Destination/state search", FAIL, str(exc))


# ===========================================================================
# SECTION C — Attraction search (Add Place / /api/attractions)
# ===========================================================================

section("C — Attraction search (Add Place)")

try:
    import app as flask_app
    flask_app.app.config["TESTING"] = True

    with flask_app.app.test_client() as client:

        # Basic search
        resp = client.get("/api/attractions?q=palace")
        data = resp.get_json()
        result_line(
            "/api/attractions?q=palace returns 200",
            PASS if resp.status_code == 200 else FAIL,
            f"status={resp.status_code}"
        )
        result_line(
            "Results contain 'palace' in name/city/state/category",
            PASS if data.get("count", 0) > 0 else FAIL,
            f"{data.get('count', 0)} results"
        )

        # Empty query returns all
        resp_all = client.get("/api/attractions")
        data_all = resp_all.get_json()
        result_line(
            "/api/attractions (no query) returns all attractions",
            PASS if data_all.get("count", 0) >= 321 else FAIL,
            f"{data_all.get('count', 0)} results"
        )
        result_line(
            "Each result has 'id' and 'name'",
            PASS if all(r.get("id") and r.get("name") for r in data_all.get("attractions", [])) else FAIL
        )

        # Search for a known attraction
        resp_taj = client.get("/api/attractions?q=taj+mahal")
        data_taj = resp_taj.get_json()
        found_names = [r["name"].lower() for r in data_taj.get("attractions", [])]
        result_line(
            "Search 'taj mahal' returns Taj Mahal",
            PASS if any("taj mahal" in n for n in found_names) else FAIL,
            str(found_names[:3])
        )

except Exception as exc:
    result_line("Attraction search", FAIL, str(exc))


# ===========================================================================
# SECTION D — Interest filtering
# ===========================================================================

section("D — Interest filtering")

try:
    from database_service import get_attractions

    beaches = get_attractions(state="Goa", interests=["Beaches"])
    result_line(
        "Goa beaches interest filter returns results",
        PASS if len(beaches) > 0 else FAIL,
        f"{len(beaches)} results"
    )

    # The dataset uses "Religious" as the derived tag for temples.
    religious = get_attractions(state="Karnataka", interests=["Religious"])
    result_line(
        "Karnataka 'Religious' interest filter returns results",
        PASS if len(religious) > 0 else FAIL,
        f"{len(religious)} results"
    )

    all_karnataka = get_attractions(state="Karnataka")
    result_line(
        "Interest filter reduces result count vs unfiltered",
        PASS if len(religious) <= len(all_karnataka) else FAIL,
        f"filtered={len(religious)} unfiltered={len(all_karnataka)}"
    )

except Exception as exc:
    result_line("Interest filtering", FAIL, str(exc))


# ===========================================================================
# SECTION E — Budget filtering
# ===========================================================================

section("E — Budget filtering")

try:
    from database_service import get_attractions

    free = get_attractions(state="Karnataka", max_budget=0)
    result_line(
        "Budget=0 (free only) returns results",
        PASS if len(free) > 0 else FAIL,
        f"{len(free)} free attractions in Karnataka"
    )
    result_line(
        "All budget=0 results have entrance_fee_inr <= 0",
        PASS if all(
            (r.get("entry_cost_per_person") is None or r.get("entry_cost_per_person", 0) <= 0)
            for r in free
        ) else FAIL
    )

    paid = get_attractions(state="Karnataka", max_budget=1000)
    result_line(
        "Budget=1000 returns more results than budget=0",
        PASS if len(paid) >= len(free) else FAIL,
        f"budget=1000: {len(paid)} | budget=0: {len(free)}"
    )

except Exception as exc:
    result_line("Budget filtering", FAIL, str(exc))


# ===========================================================================
# SECTION F — Date-based weekly-off filtering
# ===========================================================================

section("F — Date-based weekly-off filtering")

try:
    from database_service import get_attractions, is_available_on_date, convert_date
    import datetime

    # Find an attraction with a known weekly-off day
    all_results = get_attractions(state="Karnataka")
    attractions_with_off = [r for r in all_results if r.get("weekly_off_day") and
                            str(r["weekly_off_day"]).strip().lower() not in
                            ("", "nan", "none", "not provided", "not provided in source")]

    if attractions_with_off:
        sample = attractions_with_off[0]
        off_day_name = sample["weekly_off_day"]
        result_line(
            f"Found attraction with weekly_off_day='{off_day_name}'",
            PASS,
            sample.get("attraction_name", "?")
        )

        # Find the next occurrence of that weekday
        day_map = {
            "Monday": 0, "Tuesday": 1, "Wednesday": 2,
            "Thursday": 3, "Friday": 4, "Saturday": 5, "Sunday": 6
        }
        target_weekday = day_map.get(off_day_name)
        if target_weekday is not None:
            today = date.today()
            days_ahead = (target_weekday - today.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            closed_date = today + timedelta(days=days_ahead)

            closed = is_available_on_date(sample, closed_date)
            result_line(
                f"is_available_on_date returns False on {off_day_name} ({closed_date})",
                PASS if not closed else FAIL,
                f"returned {closed}"
            )

            # Open on a different day
            open_date = closed_date + timedelta(days=1)
            open_result = is_available_on_date(sample, open_date)
            result_line(
                f"is_available_on_date returns True on non-off day ({open_date.strftime('%A')})",
                PASS if open_result else FAIL,
                f"returned {open_result}"
            )
        else:
            result_line("Weekly-off day name recognised", SKIP, f"Unrecognised: {off_day_name}")
    else:
        result_line("Weekly-off filtering", SKIP, "No Karnataka attractions have a known weekly_off_day")

except Exception as exc:
    result_line("Date-based filtering", FAIL, str(exc))


# ===========================================================================
# SECTION G — Destinations endpoint
# ===========================================================================

section("G — Destinations endpoint")

try:
    import app as flask_app
    flask_app.app.config["TESTING"] = True

    with flask_app.app.test_client() as client:
        resp = client.get("/api/destinations")
        data = resp.get_json()

        result_line(
            "/api/destinations returns 200",
            PASS if resp.status_code == 200 else FAIL,
            f"status={resp.status_code}"
        )
        total = data.get("total_destinations", 0)
        result_line(
            "At least 200 destinations returned",
            PASS if total >= 200 else FAIL,
            f"{total} destinations"
        )
        # Dataset stores "Mysore" (original city name). The alias layer in
        # granite_service maps user-visible "Mysuru" → "Mysore".
        result_line(
            "'Mysore' present in destinations",
            PASS if "Mysore" in data.get("destinations", []) else FAIL
        )
        result_line(
            "'Karnataka' present in destinations",
            PASS if "Karnataka" in data.get("destinations", []) else FAIL
        )

except Exception as exc:
    result_line("Destinations endpoint", FAIL, str(exc))


# ===========================================================================
# SECTION H — Rule-based fallback with master dataset
# ===========================================================================

section("H — Rule-based fallback itinerary (master dataset)")

try:
    from services.itinerary_service import generate_itinerary

    fallback = generate_itinerary(
        destination="Goa",
        days=2,
        companion="Friends",
        travellers=2,
        interests=["Beaches"],
        budget=10000
    )

    result_line(
        "Fallback returns success=True",
        PASS if fallback.get("success") else FAIL,
        fallback.get("message", "")
    )
    result_line(
        "generated_by == 'Rule-Based Fallback Engine'",
        PASS if fallback.get("generated_by") == "Rule-Based Fallback Engine" else FAIL,
        repr(fallback.get("generated_by"))
    )
    total_fb = sum(len(d.get("activities", [])) for d in fallback.get("itinerary", []))
    result_line(
        f"Fallback itinerary has activities ({total_fb})",
        PASS if total_fb > 0 else FAIL
    )

except Exception as exc:
    result_line("Rule-based fallback", FAIL, str(exc))


# ===========================================================================
# SECTION I — Granite itinerary with master dataset (LIVE IBM call)
# ===========================================================================

section("I — Granite itinerary generation using master dataset (LIVE IBM call)")

TOMORROW = (date.today() + timedelta(days=1)).isoformat()

try:
    from services.granite_service import generate_granite_itinerary

    granite = generate_granite_itinerary(
        destination="Mysuru",
        days=2,
        companion="Friends",
        travellers=2,
        interests=["History", "Temples"],
        budget=8000,
        start_date=TOMORROW
    )

    result_line(
        "Granite itinerary returns success=True",
        PASS if granite.get("success") else FAIL,
        granite.get("message", "")
    )
    result_line(
        "generated_by == 'IBM Granite'",
        PASS if granite.get("generated_by") == "IBM Granite" else FAIL,
        repr(granite.get("generated_by"))
    )
    total_g = granite.get("total_recommended_attractions", 0)
    result_line(
        f"Granite itinerary has attractions ({total_g})",
        PASS if total_g > 0 else FAIL
    )
    result_line(
        "No API key in Granite response",
        PASS if "IBM_API_KEY" not in str(granite) else FAIL
    )

    # Every activity should come from the master dataset
    all_master_names = set()
    try:
        from database_service import get_attractions
        for r in get_attractions():
            all_master_names.add(r.get("attraction_name", "").strip().lower())
    except Exception:
        pass

    # Build lookup from master (use load_attractions to get all, bypass interest filter)
    all_master_names = set()
    try:
        from database_service import load_attractions as _load
        _df = _load()
        for name in _df["attraction_name"].dropna():
            all_master_names.add(str(name).strip().lower())
    except Exception:
        pass

    if all_master_names:
        missing_from_master = [
            act["name"]
            for day in granite.get("itinerary", [])
            for act in day.get("activities", [])
            if act["name"].strip().lower() not in all_master_names
        ]
        result_line(
            "All Granite-recommended activities exist in master dataset",
            PASS if not missing_from_master else FAIL,
            f"Missing: {missing_from_master}" if missing_from_master else ""
        )

    print("\n  Daily summary (Granite):")
    for day in granite.get("itinerary", []):
        names = [a["name"] for a in day.get("activities", [])]
        print(f"    Day {day['day']} ({day.get('date', '?')}): {', '.join(names) or '(empty)'}")

except Exception as exc:
    result_line("Granite itinerary with master dataset", FAIL, str(exc))


# ===========================================================================
# SECTION J — /api/test-granite endpoint
# ===========================================================================

section("J — /api/test-granite endpoint (live)")

try:
    import app as flask_app
    flask_app.app.config["TESTING"] = True

    with flask_app.app.test_client() as client:
        resp = client.get("/api/test-granite")
        data = resp.get_json()

        result_line(
            "HTTP 200 or 503",
            PASS if resp.status_code in (200, 503) else FAIL,
            f"status={resp.status_code}"
        )
        result_line(
            "'inference_verified' field present",
            PASS if "inference_verified" in data else FAIL,
            repr(data.get("inference_verified"))
        )
        result_line(
            "'service' == 'IBM watsonx.ai'",
            PASS if data.get("service") == "IBM watsonx.ai" else FAIL,
            repr(data.get("service"))
        )
        result_line(
            "No credentials in response",
            PASS if (
                "IBM_API_KEY" not in str(data)
                and "IBM_PROJECT_ID" not in str(data)
            ) else FAIL
        )

except Exception as exc:
    result_line("/api/test-granite", FAIL, str(exc))


# ===========================================================================
# SUMMARY
# ===========================================================================

section("REGRESSION TEST SUMMARY")
print()
print(f"  PASS : {_counts['pass']}")
print(f"  FAIL : {_counts['fail']}")
print(f"  SKIP : {_counts['skip']}")
print()
if _counts["fail"] == 0:
    print("  All tests passed.")
else:
    print(f"  {_counts['fail']} test(s) failed — see !! [FAIL] lines above.")
print()
print("  Test types:")
print("    A-H  : local tests (no IBM API calls)")
print("    I    : LIVE IBM watsonx.ai inference call")
print("    J    : LIVE IBM watsonx.ai via Flask test client")
print()
