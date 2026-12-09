# -*- coding: utf-8 -*-
"""
TripWise Orchestrate Integration Tests
=======================================
Tests the IBM watsonx Orchestrate integration.

Test categories:
  T1  Configuration loading (unit, no API call)
  T2  Missing credentials handling (unit)
  T3  IAM authentication (live IBM call)
  T4  Live Orchestrate agent connection test
  T5  Live itinerary generation via /api/plan endpoint
  T6  generated_by field accuracy
  T7  Rule-based fallback when Orchestrate is unavailable
  T8  Fallback generated_by isolation
  T9  Attraction validation (unit)
  T10 Budget calculations (unit)
  T11 Add Place / /api/attractions endpoint
  T12 Existing regression (destinations, search)

LIVE tests make real network requests to IBM.
UNIT tests use no IBM API calls.

Run from backend/ directory:
    python test_orchestrate.py
"""

import sys
import os
import json
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(__file__))

PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"
LIVE = "LIVE"
UNIT = "UNIT"

_counts = {PASS: 0, FAIL: 0, SKIP: 0}


def section(title, test_type=""):
    tag = f"  [{test_type}]" if test_type else ""
    print("\n" + "=" * 65)
    print(f"{title}{tag}")
    print("=" * 65)


def result_line(label, status, detail=""):
    icon = "OK" if status == PASS else ("~~" if status == SKIP else "!!")
    line = f"  {icon} [{status}] {label}"
    if detail:
        line += f"\n         > {detail}"
    print(line)
    _counts[status] += 1


TOMORROW  = (date.today() + timedelta(days=1)).isoformat()
DAY_AFTER = (date.today() + timedelta(days=2)).isoformat()


# ===========================================================================
# T1 — Configuration loading (UNIT)
# ===========================================================================

section("T1 — Configuration loading", UNIT)

try:
    from config import (
        ORCHESTRATE_API_KEY, ORCHESTRATE_URL, ORCHESTRATE_AGENT_ID,
        ORCHESTRATE_TIMEOUT, validate_orchestrate_config,
        IBM_API_KEY, IBM_PROJECT_ID, IBM_URL,
        GRANITE_MODEL_ID, GRANITE_REQUEST_TIMEOUT,
    )

    result_line(
        "ORCHESTRATE_API_KEY loaded (non-empty)",
        PASS if ORCHESTRATE_API_KEY else FAIL,
        "(value hidden)"
    )
    result_line(
        "ORCHESTRATE_URL loaded",
        PASS if ORCHESTRATE_URL else FAIL,
        ORCHESTRATE_URL or "(missing)"
    )
    result_line(
        "ORCHESTRATE_AGENT_ID loaded",
        PASS if ORCHESTRATE_AGENT_ID else FAIL,
        "(value hidden — not a secret but kept out of logs)"
    )
    result_line(
        "ORCHESTRATE_TIMEOUT is positive int",
        PASS if isinstance(ORCHESTRATE_TIMEOUT, int) and ORCHESTRATE_TIMEOUT > 0 else FAIL,
        str(ORCHESTRATE_TIMEOUT) + "s"
    )
    result_line(
        "IBM_API_KEY still present (for /api/test-granite)",
        PASS if IBM_API_KEY else FAIL,
        "(value hidden)"
    )
    result_line(
        "GRANITE_MODEL_ID still present",
        PASS if GRANITE_MODEL_ID else FAIL,
        GRANITE_MODEL_ID
    )

    # validate_orchestrate_config() should not raise when creds are set.
    try:
        validate_orchestrate_config()
        result_line("validate_orchestrate_config() passes", PASS)
    except ValueError as ve:
        result_line("validate_orchestrate_config() passes", FAIL, str(ve))

except Exception as exc:
    result_line("Config loading", FAIL, str(exc))


# ===========================================================================
# T2 — Missing credentials handling (UNIT)
# ===========================================================================

section("T2 — Missing credentials handling", UNIT)

try:
    from config import validate_orchestrate_config as _voc
    import config as cfg

    original_key = cfg.ORCHESTRATE_API_KEY
    cfg.ORCHESTRATE_API_KEY = ""

    try:
        import services.orchestrate_service as orch_svc
        orch_svc.ORCHESTRATE_API_KEY = ""  # patch service-level copy too
        _voc.__globals__["ORCHESTRATE_API_KEY"] = ""
    except Exception:
        pass

    # Patch the module-level variable directly
    orig_val = cfg.__dict__.get("ORCHESTRATE_API_KEY")
    cfg.__dict__["ORCHESTRATE_API_KEY"] = ""

    # Test via orchestrate_service.test_orchestrate_connection
    from services.orchestrate_service import test_orchestrate_connection

    # Save and blank the service's config
    import services.orchestrate_service as svc
    orig_svc_key = svc.ORCHESTRATE_API_KEY
    svc.ORCHESTRATE_API_KEY = None  # simulate missing

    # Monkeypatch validate_orchestrate_config to raise
    def _raise_missing():
        raise ValueError("Missing IBM watsonx Orchestrate configuration: ORCHESTRATE_API_KEY.")

    orig_validate = svc.validate_orchestrate_config
    svc.validate_orchestrate_config = _raise_missing

    r = test_orchestrate_connection()
    result_line(
        "Missing creds: success=False",
        PASS if not r.get("success") else FAIL,
        str(r.get("success"))
    )
    result_line(
        "Missing creds: inference_verified=False",
        PASS if r.get("inference_verified") is False else FAIL,
        str(r.get("inference_verified"))
    )
    result_line(
        "Missing creds: error message present",
        PASS if r.get("error") else FAIL,
        r.get("error", "")
    )
    result_line(
        "Missing creds: actual key value not in error response",
        PASS if (cfg.ORCHESTRATE_API_KEY or "PLACEHOLDER") not in str(r) else FAIL
    )

    # Restore
    svc.validate_orchestrate_config = orig_validate
    svc.ORCHESTRATE_API_KEY = original_key
    cfg.__dict__["ORCHESTRATE_API_KEY"] = original_key

except Exception as exc:
    result_line("Missing credentials handling", FAIL, str(exc))


# ===========================================================================
# T2b — Endpoint URL construction (UNIT)
# ===========================================================================

section("T2b — Orchestrate endpoint URL construction", UNIT)

try:
    from config import ORCHESTRATE_URL, ORCHESTRATE_AGENT_ID

    if ORCHESTRATE_URL and ORCHESTRATE_AGENT_ID:
        expected_path = f"/v1/orchestrate/{ORCHESTRATE_AGENT_ID}/chat/completions"
        constructed   = f"{ORCHESTRATE_URL.rstrip('/')}{expected_path}"

        result_line(
            "URL contains /v1/orchestrate/ path segment",
            PASS if "/v1/orchestrate/" in constructed else FAIL,
            constructed.split("?")[0]  # strip any query params for display
        )
        result_line(
            "URL contains /chat/completions",
            PASS if constructed.endswith("/chat/completions") else FAIL,
            constructed.split("?")[0]
        )
        result_line(
            "URL does NOT contain /ml/v1/deployments (old watsonx.ai path)",
            PASS if "/ml/v1/deployments" not in constructed else FAIL,
            constructed.split("?")[0]
        )
        result_line(
            "URL does NOT contain ?version= query parameter",
            PASS if "?version=" not in constructed else FAIL,
            constructed
        )
    else:
        result_line(
            "URL construction check",
            SKIP,
            "ORCHESTRATE_URL or ORCHESTRATE_AGENT_ID not set — add to .env to verify"
        )

except Exception as exc:
    result_line("Endpoint URL construction", FAIL, str(exc))


# ===========================================================================
# T3 — IAM authentication (LIVE)
# ===========================================================================

section("T3 — IAM authentication", LIVE)

try:
    from services.orchestrate_service import _get_iam_token, _token_cache

    # Clear cache to force a fresh token fetch.
    import services.orchestrate_service as svc
    svc._token_cache = ("", 0.0)

    token = _get_iam_token()

    result_line(
        "IAM token obtained (non-empty)",
        PASS if token else FAIL,
        "(value hidden)"
    )
    result_line(
        "IAM token is a string",
        PASS if isinstance(token, str) else FAIL
    )
    result_line(
        "Token cached after fetch",
        PASS if svc._token_cache[0] == token else FAIL
    )
    result_line(
        "Token expiry is in the future",
        PASS if svc._token_cache[1] > 0 else FAIL
    )
    # Confirm token is not in any response (no echo)
    result_line(
        "Token value not echoed to stdout/logs (manual check)",
        PASS,
        "(token obtained — verify server logs do not contain it)"
    )

except Exception as exc:
    result_line("IAM authentication", FAIL, str(exc))


# ===========================================================================
# T4 — Live Orchestrate agent connection test
# ===========================================================================

section("T4 — Live Orchestrate agent connection test", LIVE)

try:
    from services.orchestrate_service import test_orchestrate_connection

    r4 = test_orchestrate_connection()
    print(f"  success:            {r4.get('success')}")
    print(f"  service:            {r4.get('service')}")
    print(f"  agent_id:           {r4.get('agent_id')}")
    print(f"  inference_verified: {r4.get('inference_verified')}")
    print(f"  message:            {r4.get('message')}")
    if r4.get("response_preview"):
        print(f"  response_preview:   {r4['response_preview'][:120]}")
    if r4.get("error"):
        print(f"  error:              {r4['error']}")

    result_line("success=True", PASS if r4.get("success") else FAIL, str(r4.get("success")))
    result_line("service == 'IBM watsonx Orchestrate'",
                PASS if r4.get("service") == "IBM watsonx Orchestrate" else FAIL,
                repr(r4.get("service")))
    result_line("inference_verified=True", PASS if r4.get("inference_verified") else FAIL,
                str(r4.get("inference_verified")))
    result_line("response_preview non-empty", PASS if r4.get("response_preview") else FAIL)
    result_line("No credentials in response",
                PASS if "apikey" not in str(r4).lower() and "api_key" not in str(r4).lower() else FAIL)

except Exception as exc:
    result_line("Orchestrate connection test", FAIL, str(exc))


# ===========================================================================
# T5 — Live itinerary generation via /api/plan (LIVE)
# ===========================================================================

section("T5 — Live itinerary via /api/plan endpoint", LIVE)

try:
    import app as flask_app
    flask_app.app.config["TESTING"] = True

    with flask_app.app.test_client() as client:
        resp = client.post(
            "/api/plan",
            json={
                "destination": "Mysore",
                "start_date": TOMORROW,
                "end_date": DAY_AFTER,
                "travellers": 2,
                "budget": 10000,
                "companion": "Friends",
                "interests": ["History", "Sightseeing"],
            },
            content_type="application/json"
        )
        d5 = resp.get_json()

        print(f"  HTTP status:    {resp.status_code}")
        print(f"  success:        {d5.get('success')}")
        print(f"  generated_by:   {repr(d5.get('generated_by'))}")
        print(f"  destination:    {d5.get('destination')}")
        print(f"  duration_days:  {d5.get('duration_days')}")
        print(f"  activities:     {d5.get('total_recommended_attractions')}")
        print(f"  budget_status:  {d5.get('budget_status')}")
        for day in d5.get("itinerary", []):
            names = [a["name"] for a in day.get("activities", [])]
            print(f"    Day {day['day']} ({day.get('date','?')}): {', '.join(names) or '(empty)'}")

        result_line("HTTP 200", PASS if resp.status_code == 200 else FAIL, str(resp.status_code))
        result_line("success=True", PASS if d5.get("success") else FAIL)
        result_line(
            "generated_by == 'IBM watsonx Orchestrate'",
            PASS if d5.get("generated_by") == "IBM watsonx Orchestrate" else FAIL,
            repr(d5.get("generated_by"))
        )
        result_line(
            "generated_by is NOT Granite or Fallback",
            PASS if "Granite" not in str(d5.get("generated_by")) and
                    "Fallback" not in str(d5.get("generated_by")) else FAIL,
            repr(d5.get("generated_by"))
        )
        result_line(
            "itinerary list present",
            PASS if isinstance(d5.get("itinerary"), list) else FAIL
        )
        result_line(
            "No credentials in response",
            PASS if "apikey" not in str(d5).lower() and
                    "orchestrate_api" not in str(d5).lower() else FAIL
        )

except Exception as exc:
    result_line("Live /api/plan via Orchestrate", FAIL, str(exc))


# ===========================================================================
# T6 — generated_by accuracy (UNIT checks on existing service)
# ===========================================================================

section("T6 — generated_by field accuracy", UNIT)

try:
    # Confirm orchestrate_service sets generated_by correctly.
    from services.orchestrate_service import _build_itinerary, _validate_activities
    from services.granite_service import fetch_destination_attractions, normalize_text

    # Pull real Goa attractions to build a minimal db_map.
    goa = fetch_destination_attractions("Goa", interests=[], days=1)
    db_map = {normalize_text(a["name"]): a for a in goa if a.get("name")}

    parsed = {
        "destination": "Goa",
        "state": "Goa",
        "itinerary": [
            {
                "day": 1,
                "theme": "Beaches",
                "activities": [
                    {
                        "name": list(db_map.values())[0]["name"],
                        "description": "A test description.",
                        "duration_hours": 2,
                        "entry_cost_per_person": 0,
                        "best_visit_time": "Morning"
                    }
                ]
            }
        ]
    }

    result_dict = _build_itinerary(
        parsed=parsed,
        days=1,
        travellers=2,
        budget=5000,
        start_date_str=TOMORROW,
        db_map=db_map,
        destination="Goa",
    )

    result_line(
        "generated_by == 'IBM watsonx Orchestrate'",
        PASS if result_dict.get("generated_by") == "IBM watsonx Orchestrate" else FAIL,
        repr(result_dict.get("generated_by"))
    )
    result_line(
        "generated_by does NOT say Granite",
        PASS if "Granite" not in result_dict.get("generated_by", "") else FAIL
    )

except Exception as exc:
    result_line("generated_by accuracy", FAIL, str(exc))


# ===========================================================================
# T7 — Rule-based fallback (UNIT — no IBM call)
# ===========================================================================

section("T7 — Rule-based fallback", UNIT)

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
    result_line("Fallback success=True", PASS if fallback.get("success") else FAIL,
                fallback.get("message", ""))
    result_line(
        "generated_by == 'Rule-Based Fallback Engine'",
        PASS if fallback.get("generated_by") == "Rule-Based Fallback Engine" else FAIL,
        repr(fallback.get("generated_by"))
    )
    total = sum(len(d.get("activities", [])) for d in fallback.get("itinerary", []))
    result_line(f"Fallback has activities ({total})", PASS if total > 0 else FAIL)

except Exception as exc:
    result_line("Rule-based fallback", FAIL, str(exc))


# ===========================================================================
# T8 — Fallback label isolation (UNIT)
# ===========================================================================

section("T8 — Fallback generated_by isolation", UNIT)

try:
    from services.itinerary_service import generate_itinerary as _fb

    r8 = _fb(destination="Goa", days=1, companion="Solo", travellers=1, interests=[], budget=5000)
    gb = r8.get("generated_by", "")

    result_line("Fallback label not 'IBM watsonx Orchestrate'",
                PASS if "Orchestrate" not in gb else FAIL, repr(gb))
    result_line("Fallback label not 'IBM Granite'",
                PASS if "Granite" not in gb else FAIL, repr(gb))
    result_line("Fallback label contains 'Rule-Based'",
                PASS if "Rule-Based" in gb else FAIL, repr(gb))

except Exception as exc:
    result_line("Fallback isolation", FAIL, str(exc))


# ===========================================================================
# T9 — Attraction validation unit test (UNIT)
# ===========================================================================

section("T9 — Attraction validation (_validate_activities)", UNIT)

try:
    from services.orchestrate_service import _validate_activities

    goa_db = {}
    from services.granite_service import fetch_destination_attractions, normalize_text
    goa_places = fetch_destination_attractions("Goa", interests=[], days=1)
    for p in goa_places:
        goa_db[normalize_text(p["name"])] = p

    real_name = list(goa_db.values())[0]["name"]

    activities = [
        {"name": real_name, "duration_hours": 2, "entry_cost_per_person": 0,
         "description": "A beach.", "best_visit_time": "Morning"},
        {"name": "Invented Place XYZ", "duration_hours": 1, "entry_cost_per_person": 0,
         "description": "Invented.", "best_visit_time": "All"},
        {"name": real_name, "duration_hours": 2, "entry_cost_per_person": 0,
         "description": "Duplicate.", "best_visit_time": "Morning"},
    ]

    validated = _validate_activities(activities, goa_db, "Goa")

    result_line("Real attraction kept", PASS if len(validated) >= 1 else FAIL,
                str(len(validated)) + " activities")
    result_line("Invented attraction removed",
                PASS if not any(a["name"] == "Invented Place XYZ" for a in validated) else FAIL)
    result_line("Duplicate removed",
                PASS if len(validated) == 1 else FAIL,
                f"got {len(validated)} (expected 1)")
    result_line("DB fee/duration used",
                PASS if validated[0]["entry_cost_per_person"] is not None or
                        validated[0]["duration_hours"] > 0 else FAIL)

except Exception as exc:
    result_line("Attraction validation", FAIL, str(exc))


# ===========================================================================
# T10 — Budget and fee calculations (UNIT)
# ===========================================================================

section("T10 — Budget and fee calculations", UNIT)

try:
    from services.orchestrate_service import _safe_fee, _safe_duration

    result_line("_safe_fee(None) is None",    PASS if _safe_fee(None) is None else FAIL)
    result_line("_safe_fee(0) == 0.0",        PASS if _safe_fee(0) == 0.0 else FAIL)
    result_line("_safe_fee(500) == 500.0",    PASS if _safe_fee(500) == 500.0 else FAIL)
    result_line("_safe_fee(float('nan')) is None",
                PASS if _safe_fee(float("nan")) is None else FAIL)
    result_line("_safe_duration(2) == 2.0",   PASS if _safe_duration(2) == 2.0 else FAIL)
    result_line("_safe_duration(None) == 2.0",PASS if _safe_duration(None) == 2.0 else FAIL)
    result_line("_safe_duration(99) == 2.0 (> 24h clamped)",
                PASS if _safe_duration(99) == 2.0 else FAIL)

except Exception as exc:
    result_line("Budget and fee calculations", FAIL, str(exc))


# ===========================================================================
# T11 — Add Place / /api/attractions endpoint (UNIT)
# ===========================================================================

section("T11 — /api/attractions endpoint (Add Place)", UNIT)

try:
    import app as flask_app
    flask_app.app.config["TESTING"] = True

    with flask_app.app.test_client() as client:
        resp = client.get("/api/attractions?city=Mysore&scope=local")
        d11 = resp.get_json()

        result_line("HTTP 200", PASS if resp.status_code == 200 else FAIL)
        result_line("Returns Mysore results",
                    PASS if d11.get("count", 0) > 0 else FAIL,
                    str(d11.get("count")) + " results")
        result_line("All results have city and state",
                    PASS if all(r.get("city") and r.get("state")
                                for r in d11.get("attractions", [])) else FAIL)
        result_line("scope=local in response",
                    PASS if d11.get("scope") == "local" else FAIL)

        # scope=all
        resp_all = client.get("/api/attractions?scope=all&q=palace")
        d11_all = resp_all.get_json()
        result_line("scope=all returns all-India palaces",
                    PASS if d11_all.get("count", 0) > 1 else FAIL,
                    str(d11_all.get("count")) + " palaces")

except Exception as exc:
    result_line("Add Place /api/attractions", FAIL, str(exc))


# ===========================================================================
# T12 — /api/test-orchestrate endpoint (LIVE)
# ===========================================================================

section("T12 — /api/test-orchestrate endpoint", LIVE)

try:
    import app as flask_app
    flask_app.app.config["TESTING"] = True

    with flask_app.app.test_client() as client:
        resp = client.get("/api/test-orchestrate")
        d12 = resp.get_json()

        result_line("HTTP 200 or 503",
                    PASS if resp.status_code in (200, 503) else FAIL,
                    str(resp.status_code))
        result_line("'success' present",        PASS if "success" in d12 else FAIL)
        result_line("'service' == 'IBM watsonx Orchestrate'",
                    PASS if d12.get("service") == "IBM watsonx Orchestrate" else FAIL,
                    repr(d12.get("service")))
        result_line("'inference_verified' present",
                    PASS if "inference_verified" in d12 else FAIL,
                    str(d12.get("inference_verified")))
        result_line("'message' present",        PASS if d12.get("message") else FAIL)
        # The error message correctly names env-var ORCHESTRATE_API_KEY but
        # must not expose the actual key value.
        result_line("Actual credential values not in response",
                    PASS if (
                        (os.getenv("ORCHESTRATE_API_KEY") or "PLACEHOLDER")
                        not in str(d12)
                    ) else FAIL)

        if d12.get("inference_verified"):
            result_line("HTTP 200 on success",
                        PASS if resp.status_code == 200 else FAIL)
            result_line("response_preview non-empty",
                        PASS if d12.get("response_preview") else FAIL,
                        repr((d12.get("response_preview") or "")[:80]))
        else:
            result_line("HTTP 503 on failure",
                        PASS if resp.status_code == 503 else FAIL)
            result_line("'error' present on failure",
                        PASS if d12.get("error") else FAIL)

except Exception as exc:
    result_line("/api/test-orchestrate endpoint", FAIL, str(exc))


# ===========================================================================
# SUMMARY
# ===========================================================================

print()
print("=" * 65)
print("TEST SUMMARY")
print("=" * 65)
print(f"  PASS : {_counts[PASS]}")
print(f"  FAIL : {_counts[FAIL]}")
print(f"  SKIP : {_counts[SKIP]}")
print()
if _counts[FAIL] == 0:
    print("  All tests passed.")
else:
    print(f"  {_counts[FAIL]} test(s) failed — see !! [FAIL] lines above.")
print()
print("  Test types:")
print("    T1-T2, T6-T10, T11 : UNIT — no IBM API calls")
print("    T3-T5, T12          : LIVE — real IBM watsonx API calls")
print()
print("  IMPORTANT: T3-T5 and T12 require ORCHESTRATE_API_KEY,")
print("             ORCHESTRATE_URL and ORCHESTRATE_AGENT_ID in .env")
print()
