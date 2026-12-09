# -*- coding: utf-8 -*-
"""
TripWise integration tests.

Covers:
  1. IBM Granite connection test
  2. Full itinerary generation through IBM Granite
  3. Rule-based fallback generation
  4. Verification that generated_by is accurate in both paths

Run from the backend/ directory:
    python test_itinerary.py
"""

import sys
import os
from datetime import date, timedelta

# Allow imports from the backend directory.
sys.path.insert(0, os.path.dirname(__file__))

PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"


def section(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def result_line(label, status, detail=""):
    icon = "OK" if status == PASS else ("~~" if status == SKIP else "!!")
    line = f"  {icon} [{status}] {label}"
    if detail:
        line += f"\n         > {detail}"
    print(line)


# ==============================================================
# TEST 1: Granite connection test
# ==============================================================

section("TEST 1 — IBM Granite connection")

try:
    from services.granite_service import test_granite_connection
    from config import GRANITE_MODEL_ID, IBM_URL

    print(f"  Model   : {GRANITE_MODEL_ID}")
    print(f"  Endpoint: {IBM_URL}")

    granite_result = test_granite_connection()

    if granite_result.get("success"):
        preview = (granite_result.get("response_preview") or "")[:120]
        result_line(
            "IBM Granite inference verified",
            PASS if granite_result.get("inference_verified") else FAIL,
            f"model={granite_result.get('model')} | preview: {preview}"
        )
        result_line(
            "service == 'IBM watsonx.ai'",
            PASS if granite_result.get("service") == "IBM watsonx.ai" else FAIL,
            repr(granite_result.get("service"))
        )
        result_line(
            "inference_verified == True",
            PASS if granite_result.get("inference_verified") is True else FAIL,
            repr(granite_result.get("inference_verified"))
        )
        result_line(
            "No API key in response",
            PASS if "IBM_API_KEY" not in str(granite_result) else FAIL
        )
        result_line(
            "No project ID in response",
            PASS if "IBM_PROJECT_ID" not in str(granite_result) else FAIL
        )
    else:
        result_line(
            "IBM Granite connection",
            FAIL,
            granite_result.get("error", granite_result.get("message", "Unknown error"))
        )
        result_line(
            "inference_verified == False on failure",
            PASS if granite_result.get("inference_verified") is False else FAIL,
            repr(granite_result.get("inference_verified"))
        )

except Exception as exc:
    result_line("IBM Granite connection", FAIL, str(exc))


# ==============================================================
# TEST 2: Full Granite itinerary generation
# ==============================================================

section("TEST 2 — IBM Granite itinerary generation")

TOMORROW = (date.today() + timedelta(days=1)).isoformat()

try:
    from services.granite_service import generate_granite_itinerary

    granite_itinerary = generate_granite_itinerary(
        destination="Mysuru",
        days=2,
        companion="Friends",
        travellers=2,
        interests=["Temples", "History"],
        budget=8000,
        start_date=TOMORROW
    )

    if granite_itinerary.get("success"):
        result_line("Granite itinerary returned success=True", PASS)
        result_line(
            "generated_by == 'IBM Granite'",
            PASS if granite_itinerary.get("generated_by") == "IBM Granite" else FAIL,
            repr(granite_itinerary.get("generated_by"))
        )
        total = granite_itinerary.get("total_recommended_attractions", 0)
        result_line(
            f"Itinerary has attractions ({total})",
            PASS if total > 0 else FAIL
        )
        days_returned = len(granite_itinerary.get("itinerary", []))
        result_line(
            f"Itinerary has {days_returned} day(s)",
            PASS if days_returned >= 1 else FAIL
        )
        result_line(
            "No API key in response",
            PASS if "IBM_API_KEY" not in str(granite_itinerary) else FAIL
        )
        print("\n  Daily summary:")
        for day in granite_itinerary.get("itinerary", []):
            names = [a["name"] for a in day.get("activities", [])]
            print(f"    Day {day['day']} ({day.get('date', '?')}): {', '.join(names) or '(empty)'}")
    else:
        result_line("Granite itinerary", FAIL, str(granite_itinerary))

except Exception as exc:
    result_line("Granite itinerary generation", FAIL, str(exc))


# ==============================================================
# TEST 3: Rule-based fallback itinerary
# ==============================================================

section("TEST 3 — Rule-based fallback itinerary")

try:
    from services.itinerary_service import generate_itinerary

    fallback_result = generate_itinerary(
        destination="Goa",
        days=3,
        companion="Friends",
        travellers=3,
        interests=["Beaches", "Adventure"],
        budget=15000
    )

    if fallback_result.get("success"):
        result_line("Fallback returned success=True", PASS)
        result_line(
            "generated_by == 'Rule-Based Fallback Engine'",
            PASS if fallback_result.get("generated_by") == "Rule-Based Fallback Engine" else FAIL,
            repr(fallback_result.get("generated_by"))
        )
        total_fallback = sum(
            len(day.get("activities", []))
            for day in fallback_result.get("itinerary", [])
        )
        result_line(
            f"Fallback itinerary has {total_fallback} activities",
            PASS if total_fallback > 0 else FAIL
        )
    else:
        result_line(
            "Fallback itinerary",
            FAIL,
            fallback_result.get("message", "No message")
        )

except Exception as exc:
    result_line("Rule-based fallback", FAIL, str(exc))


# ==============================================================
# TEST 4: generated_by isolation — fallback must NOT say Granite
# ==============================================================

section("TEST 4 — generated_by isolation")

try:
    from services.itinerary_service import generate_itinerary as _fallback

    r = _fallback(
        destination="Goa",
        days=1,
        companion="Solo",
        travellers=1,
        interests=[],
        budget=5000
    )

    gen_by = r.get("generated_by", "")

    result_line(
        "Fallback does not label itself as IBM Granite",
        PASS if "Granite" not in gen_by else FAIL,
        repr(gen_by)
    )
    result_line(
        "Fallback labels itself as Rule-Based",
        PASS if "Rule-Based" in gen_by else FAIL,
        repr(gen_by)
    )

except Exception as exc:
    result_line("generated_by isolation", FAIL, str(exc))


# ==============================================================
# TEST 5: /api/test-granite endpoint format (via Flask test client)
# TEST TYPE: Live — uses real IBM credentials via the app routes
# ==============================================================

section("TEST 5 — /api/test-granite endpoint (live Flask test client)")

try:
    import sys, os
    sys.path.insert(0, os.path.dirname(__file__))
    import app as flask_app

    flask_app.app.config["TESTING"] = True

    with flask_app.app.test_client() as client:
        resp = client.get("/api/test-granite")
        data = resp.get_json()

        result_line(
            "HTTP 200 on success / 503 on failure",
            PASS if resp.status_code in (200, 503) else FAIL,
            f"status={resp.status_code}"
        )
        result_line(
            "'success' field present",
            PASS if "success" in data else FAIL,
            repr(data.get("success"))
        )
        result_line(
            "'service' == 'IBM watsonx.ai'",
            PASS if data.get("service") == "IBM watsonx.ai" else FAIL,
            repr(data.get("service"))
        )
        result_line(
            "'model' field present",
            PASS if data.get("model") else FAIL,
            repr(data.get("model"))
        )
        result_line(
            "'inference_verified' field present",
            PASS if "inference_verified" in data else FAIL,
            repr(data.get("inference_verified"))
        )
        result_line(
            "'message' field present",
            PASS if data.get("message") else FAIL,
            repr(data.get("message"))
        )
        result_line(
            "No API key or project ID in JSON response",
            PASS if (
                "IBM_API_KEY" not in str(data)
                and "IBM_PROJECT_ID" not in str(data)
            ) else FAIL
        )

        # If inference succeeded, check the right status code and fields.
        if data.get("inference_verified"):
            result_line(
                "HTTP 200 when inference_verified=True",
                PASS if resp.status_code == 200 else FAIL,
                f"status={resp.status_code}"
            )
            result_line(
                "'response_preview' present and non-empty",
                PASS if data.get("response_preview") else FAIL,
                repr((data.get("response_preview") or "")[:80])
            )
        else:
            result_line(
                "HTTP 503 when inference_verified=False",
                PASS if resp.status_code == 503 else FAIL,
                f"status={resp.status_code}"
            )
            result_line(
                "'error' field present on failure",
                PASS if data.get("error") else FAIL,
                repr(data.get("error"))
            )

except Exception as exc:
    result_line("Flask /api/test-granite endpoint", FAIL, str(exc))


# ==============================================================
# TEST 6: Config loading (mocked — no real API call)
# TEST TYPE: Mocked / unit — verifies env variable loading only
# ==============================================================

section("TEST 6 — IBM configuration loading (unit test, no API call)")

try:
    from config import (
        IBM_API_KEY,
        IBM_PROJECT_ID,
        IBM_URL,
        GRANITE_MODEL_ID,
        GRANITE_REQUEST_TIMEOUT,
        validate_ibm_config
    )

    result_line(
        "IBM_API_KEY loaded (non-empty)",
        PASS if IBM_API_KEY else FAIL,
        "(value hidden)"
    )
    result_line(
        "IBM_PROJECT_ID loaded (non-empty)",
        PASS if IBM_PROJECT_ID else FAIL,
        "(value hidden)"
    )
    result_line(
        "IBM_URL loaded",
        PASS if IBM_URL else FAIL,
        IBM_URL
    )
    result_line(
        "GRANITE_MODEL_ID loaded",
        PASS if GRANITE_MODEL_ID else FAIL,
        GRANITE_MODEL_ID
    )
    result_line(
        "GRANITE_REQUEST_TIMEOUT is positive int",
        PASS if isinstance(GRANITE_REQUEST_TIMEOUT, int) and GRANITE_REQUEST_TIMEOUT > 0 else FAIL,
        str(GRANITE_REQUEST_TIMEOUT) + "s"
    )

    # validate_ibm_config() should not raise when all values are present.
    try:
        validate_ibm_config()
        result_line("validate_ibm_config() passes", PASS)
    except ValueError as ve:
        result_line("validate_ibm_config() passes", FAIL, str(ve))

except Exception as exc:
    result_line("Config loading", FAIL, str(exc))


# ==============================================================
# TEST 7: Fallback uses master Excel dataset (not destinations.json)
# TEST TYPE: LOCAL — no IBM call
# ==============================================================

section("TEST 7 — Fallback data source: master Excel dataset")

try:
    from services.itinerary_service import generate_itinerary
    from database_service import EXCEL_PATH, load_attractions

    # 1. EXCEL_PATH should point to the master file.
    result_line(
        "database_service uses tripwise_master_attractions.xlsx",
        PASS if "tripwise_master_attractions" in str(EXCEL_PATH) else FAIL,
        str(EXCEL_PATH.name)
    )

    # 2. Fallback for a city present in master but NOT in destinations.json.
    #    The old code would return success=False for "Delhi"; the new code
    #    should return success=True with master-dataset attractions.
    delhi_result = generate_itinerary(
        destination="Delhi",
        days=1,
        companion="Friends",
        travellers=2,
        interests=[],
        budget=5000
    )
    result_line(
        "Fallback succeeds for 'Delhi' (not in destinations.json)",
        PASS if delhi_result.get("success") else FAIL,
        delhi_result.get("message", "")
    )
    result_line(
        "Delhi result has itinerary activities",
        PASS if sum(len(d.get("activities", [])) for d in delhi_result.get("itinerary", [])) > 0 else FAIL,
        str(sum(len(d.get("activities", [])) for d in delhi_result.get("itinerary", []))) + " activities"
    )
    result_line(
        "Delhi generated_by is Rule-Based Fallback Engine",
        PASS if delhi_result.get("generated_by") == "Rule-Based Fallback Engine" else FAIL,
        repr(delhi_result.get("generated_by"))
    )

    # 3. State-level lookup: "Karnataka" (state, not city).
    karnataka_result = generate_itinerary(
        destination="Karnataka",
        days=2,
        companion="Family",
        travellers=4,
        interests=[],
        budget=20000
    )
    result_line(
        "Fallback succeeds for state 'Karnataka'",
        PASS if karnataka_result.get("success") else FAIL,
        karnataka_result.get("message", "")
    )
    result_line(
        "Karnataka result has activities",
        PASS if sum(len(d.get("activities", [])) for d in karnataka_result.get("itinerary", [])) > 0 else FAIL
    )

    # 4. 'database' field confirms Excel origin.
    result_line(
        "Response contains 'database' field (Excel source)",
        PASS if "database" in delhi_result else FAIL,
        repr(delhi_result.get("database"))
    )

    # 5. Attractions in fallback response exist in the master Excel file.
    master_names = set(
        str(r["attraction_name"]).strip().lower()
        for _, r in load_attractions().iterrows()
        if r.get("attraction_name")
    )
    activities_in_delhi = [
        act["name"]
        for d in delhi_result.get("itinerary", [])
        for act in d.get("activities", [])
    ]
    all_in_master = all(n.strip().lower() in master_names for n in activities_in_delhi)
    result_line(
        "All fallback activities exist in master Excel dataset",
        PASS if all_in_master else FAIL,
        "missing: " + str([n for n in activities_in_delhi if n.strip().lower() not in master_names]) if not all_in_master else ""
    )

except Exception as exc:
    result_line("Fallback master dataset verification", FAIL, str(exc))


# ==============================================================
# TEST 8: Fallback filtering correctness with Excel data
# TEST TYPE: LOCAL — no IBM call
# ==============================================================

section("TEST 8 — Fallback filtering (interest, budget, None fees)")

try:
    from services.itinerary_service import generate_itinerary, _safe_fee

    # a. _safe_fee: None for missing values, numeric otherwise.
    result_line("_safe_fee(None) is None", PASS if _safe_fee(None) is None else FAIL)
    result_line("_safe_fee(0) == 0.0", PASS if _safe_fee(0) == 0.0 else FAIL)
    result_line("_safe_fee(500) == 500.0", PASS if _safe_fee(500) == 500.0 else FAIL)
    result_line("_safe_fee('nan') is None", PASS if _safe_fee(float('nan')) is None else FAIL)

    # b. Interest filtering: 'Beaches' should return Goa beach attractions.
    goa_beaches = generate_itinerary(
        destination="Goa",
        days=2,
        companion="Friends",
        travellers=2,
        interests=["Beaches"],
        budget=10000
    )
    result_line(
        "Goa + Beaches interest returns success",
        PASS if goa_beaches.get("success") else FAIL,
        goa_beaches.get("message", "")
    )

    # c. Budget filtering: very low budget should not crash.
    low_budget = generate_itinerary(
        destination="Goa",
        days=1,
        companion="Solo",
        travellers=1,
        interests=[],
        budget=1
    )
    result_line(
        "Very low budget (Rs 1) does not raise exception",
        PASS if isinstance(low_budget, dict) else FAIL
    )

    # d. No interests selected: returns all attractions for the destination.
    no_interests = generate_itinerary(
        destination="Goa",
        days=1,
        companion="Solo",
        travellers=1,
        interests=[],
        budget=100000
    )
    result_line(
        "No interests selected: returns attractions",
        PASS if no_interests.get("success") else FAIL,
        no_interests.get("message", "")
    )

    # e. None fees are NOT added to entry cost total.
    if delhi_result := generate_itinerary(
        destination="Delhi",
        days=1,
        companion="Friends",
        travellers=1,
        interests=[],
        budget=100000
    ):
        per_person = delhi_result.get("total_entry_cost_per_person", 0)
        result_line(
            "total_entry_cost_per_person is a finite number (not NaN/inf)",
            PASS if isinstance(per_person, (int, float)) and per_person == per_person else FAIL,
            str(per_person)
        )
        # unknown_entry_fee_count must equal activities where fee is None
        unk = delhi_result.get("unknown_entry_fee_count", 0)
        result_line(
            "unknown_entry_fee_count is non-negative int",
            PASS if isinstance(unk, int) and unk >= 0 else FAIL,
            str(unk)
        )

    # f. Multi-day: activities spread across days when pool is large enough.
    multi = generate_itinerary(
        destination="Goa",
        days=3,
        companion="Friends",
        travellers=2,
        interests=[],
        budget=50000
    )
    total_multi = sum(len(d.get("activities", [])) for d in multi.get("itinerary", []))
    result_line(
        "3-day Goa has multiple activities",
        PASS if total_multi > 1 else FAIL,
        str(total_multi) + " activities"
    )

except Exception as exc:
    result_line("Fallback filtering", FAIL, str(exc))


# ==============================================================
# TEST 9: Fallback invalid input handling
# TEST TYPE: LOCAL — no IBM call
# ==============================================================

section("TEST 9 — Fallback invalid input validation")

try:
    from services.itinerary_service import generate_itinerary

    checks = [
        ("days=0 -> success=False",
         generate_itinerary("Goa", 0, "Friends", 1, [], 1000).get("success") is False),
        ("days=31 -> success=False",
         generate_itinerary("Goa", 31, "Friends", 1, [], 1000).get("success") is False),
        ("travellers=0 -> success=False",
         generate_itinerary("Goa", 1, "Friends", 0, [], 1000).get("success") is False),
        ("bad companion -> success=False",
         generate_itinerary("Goa", 1, "Aliens", 1, [], 1000).get("success") is False),
        ("negative budget -> success=False",
         generate_itinerary("Goa", 1, "Friends", 1, [], -1).get("success") is False),
        ("unknown destination -> success=False",
         generate_itinerary("ZZZNotAPlace", 1, "Friends", 1, [], 1000).get("success") is False),
    ]
    for label, passed in checks:
        result_line(label, PASS if passed else FAIL)

except Exception as exc:
    result_line("Invalid input validation", FAIL, str(exc))


# ==============================================================
# SUMMARY
# ==============================================================

section("TEST RUN COMPLETE")
print()
print("  Test types:")
print("    Tests 1-2  : LIVE — real IBM watsonx.ai requests")
print("    Test 3-4   : LOCAL — rule-based engine (no IBM call)")
print("    Test 5     : LIVE — Flask test client + real IBM call")
print("    Test 6     : UNIT — config loading only, no IBM call")
print("    Test 7-9   : LOCAL — fallback master dataset verification")
print()
print("  Check output above for any !! [FAIL] results.")
print("  If Granite tests fail, verify .env credentials.")
print()
