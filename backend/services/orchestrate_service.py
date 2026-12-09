"""
orchestrate_service.py
======================
Integrates IBM watsonx Orchestrate into TripWise.

Authentication
--------------
Authentication uses an IBM Cloud IAM bearer token obtained by
exchanging ORCHESTRATE_API_KEY at:

    POST https://iam.cloud.ibm.com/identity/token

The token is sent as `Authorization: Bearer <token>` on every
Orchestrate API call.

Agent invocation endpoint
--------------------------
    POST {ORCHESTRATE_URL}/v1/orchestrate/{ORCHESTRATE_AGENT_ID}/chat/completions

Where:
  ORCHESTRATE_URL      is the full Orchestrate service instance URL,
                       e.g. https://api.us-south.assistant.watson.cloud.ibm.com/instances/<tenant_id>
  ORCHESTRATE_AGENT_ID is the agent ID shown on the agent's detail page
                       in the watsonx Orchestrate UI.

Payload: OpenAI-compatible chat-completions messages array
    { "messages": [{ "role": "user", "content": "..." }] }

Response: OpenAI-compatible chat-completions structure
    { "choices": [{ "message": { "role": "assistant", "content": "..." } }] }

The agent's `content` is a free-text response that this module parses
into TripWise's structured itinerary format.  Python performs all
numerical calculations (fees, durations, budget totals).

IMPORTANT
---------
- Never log or return credential values.
- Handle token expiry: re-fetch a fresh token on 401 responses.
- Never call Granite as a substitute.
"""

import json
import logging
import math
import re
import time
from datetime import date, datetime, timedelta

import requests

from config import (
    ORCHESTRATE_API_KEY,
    ORCHESTRATE_URL,
    ORCHESTRATE_AGENT_ID,
    ORCHESTRATE_TIMEOUT,
    validate_orchestrate_config,
)
from services.granite_service import (
    fetch_destination_attractions,
    normalize_text,
    safe_number,
    parse_trip_date,
)

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# CONSTANTS
# ------------------------------------------------------------------

IAM_TOKEN_URL     = "https://iam.cloud.ibm.com/identity/token"
MAX_HOURS_PER_DAY = 8
# CHAT_API_VERSION is not used for the Orchestrate endpoint.

# Simple in-process token cache: (token_string, expiry_epoch_seconds)
_token_cache: tuple[str, float] = ("", 0.0)


# ------------------------------------------------------------------
# 1. IAM AUTHENTICATION
# ------------------------------------------------------------------

def _get_iam_token() -> str:
    """
    Return a valid IBM Cloud IAM bearer token.

    Exchanges ORCHESTRATE_API_KEY for a token at the IBM Cloud IAM
    endpoint.  Caches the token and refreshes it 60 s before it expires
    to avoid mid-request expiry.

    Raises RuntimeError on authentication failure.
    Never logs or returns the API key.
    """
    global _token_cache
    token, expiry = _token_cache

    # Return cached token if it has > 60 s remaining.
    if token and time.time() < expiry - 60:
        return token

    logger.info("Fetching fresh IBM Cloud IAM bearer token.")

    try:
        resp = requests.post(
            IAM_TOKEN_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
                "apikey": ORCHESTRATE_API_KEY,
            },
            timeout=30,
        )
    except requests.exceptions.Timeout:
        raise RuntimeError(
            "IAM token request timed out. Check your network connection."
        )
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(
            f"IAM token request failed: {type(exc).__name__}."
        ) from exc

    if resp.status_code != 200:
        # Do not include response body — it may contain key material.
        raise RuntimeError(
            f"IBM Cloud IAM authentication failed (HTTP {resp.status_code}). "
            "Check ORCHESTRATE_API_KEY in your .env file."
        )

    payload = resp.json()
    new_token = payload.get("access_token", "")
    expires_in = int(payload.get("expires_in", 3600))

    if not new_token:
        raise RuntimeError(
            "IBM Cloud IAM returned an empty access_token."
        )

    _token_cache = (new_token, time.time() + expires_in)
    logger.info("IAM bearer token obtained (expires in %ds).", expires_in)
    return new_token


# ------------------------------------------------------------------
# 2. CALL THE DEPLOYED AGENT
# ------------------------------------------------------------------

def _invoke_agent(prompt: str) -> str:
    """
    Send `prompt` to the watsonx Orchestrate agent and return the
    assistant's raw text response.

    Endpoint:
        POST {ORCHESTRATE_URL}/v1/orchestrate/{ORCHESTRATE_AGENT_ID}/chat/completions

    ORCHESTRATE_URL must be the full Orchestrate service instance URL,
    including the /instances/<tenant_id> segment, e.g.:
        https://api.us-south.assistant.watson.cloud.ibm.com/instances/<tenant_id>

    Raises RuntimeError with a safe message on any failure.
    Never logs or returns credential values.
    """
    token = _get_iam_token()

    url = (
        f"{ORCHESTRATE_URL.rstrip('/')}"
        f"/v1/orchestrate/{ORCHESTRATE_AGENT_ID}/chat/completions"
    )

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    body = {
        "stream": False,
        "messages": [
            {"role": "user", "content": prompt}
        ]
    }

    logger.info(
        "Invoking Orchestrate agent agent_id=%s",
        ORCHESTRATE_AGENT_ID,
    )

    try:
        resp = requests.post(
            url,
            headers=headers,
            json=body,
            timeout=ORCHESTRATE_TIMEOUT,
        )
    except requests.exceptions.Timeout:
        raise RuntimeError(
            f"Orchestrate agent request timed out after {ORCHESTRATE_TIMEOUT}s."
        )
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(
            f"Orchestrate agent request failed: {type(exc).__name__}."
        ) from exc

    # On 401, invalidate the cache and try once more with a fresh token.
    if resp.status_code == 401:
        global _token_cache
        _token_cache = ("", 0.0)
        logger.warning("Received 401 from Orchestrate; refreshing token and retrying.")
        token = _get_iam_token()
        headers["Authorization"] = f"Bearer {token}"
        try:
            resp = requests.post(
                url, headers=headers, json=body, timeout=ORCHESTRATE_TIMEOUT
            )
        except requests.exceptions.RequestException as exc:
            raise RuntimeError(
                f"Orchestrate agent retry failed: {type(exc).__name__}."
            ) from exc

    if resp.status_code == 403:
        raise RuntimeError(
            "Orchestrate agent access denied (HTTP 403). "
            "Check ORCHESTRATE_API_KEY and ORCHESTRATE_AGENT_ID."
        )
    if resp.status_code == 404:
        raise RuntimeError(
            "Orchestrate agent not found (HTTP 404). "
            "Check ORCHESTRATE_AGENT_ID and that ORCHESTRATE_URL includes "
            "the full instance path (/instances/<tenant_id>)."
        )
    if resp.status_code == 429:
        raise RuntimeError(
            "Orchestrate agent rate limit exceeded (HTTP 429). Try again later."
        )
    if resp.status_code != 200:
        raise RuntimeError(
            f"Orchestrate agent returned HTTP {resp.status_code}."
        )

    try:
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError(
            "Orchestrate agent returned an unexpected response structure."
        ) from exc

    logger.info(
        "Orchestrate agent responded successfully (agent_id=%s).",
        ORCHESTRATE_AGENT_ID,
    )
    return content


# ------------------------------------------------------------------
# 3. BUILD THE ITINERARY PROMPT
# ------------------------------------------------------------------

def _build_prompt(
    destination: str,
    days: int,
    companion: str,
    travellers: int,
    interests: list,
    budget: float,
    start_date: str,
    attractions: list,
) -> str:
    """
    Build the structured prompt sent to the TripWise Travel Coordinator agent.

    Attraction data from the Excel database is embedded so the agent
    can use verified facts (names, fees, durations, categories) while
    also drawing on its own knowledge-base descriptions.
    """
    per_person = budget / travellers if travellers else budget
    interest_str = ", ".join(interests) if interests else "general sightseeing"

    # Summarise each attraction (max 50 to stay within token limits).
    attraction_lines = []
    for a in attractions[:50]:
        fee = a.get("entry_cost_per_person")
        fee_str = f"₹{int(fee)}" if (fee is not None and not math.isnan(float(fee))) else "fee unknown"
        dur = a.get("duration_hours") or 2
        try:
            dur = float(dur)
        except (TypeError, ValueError):
            dur = 2.0
        line = (
            f"- {a['name']} ({a.get('category', 'Attraction')}, "
            f"{a.get('city', destination)}, {a.get('state', '')}) "
            f"| Duration: {dur:.1f}h | Entry: {fee_str}"
        )
        attraction_lines.append(line)

    attractions_block = "\n".join(attraction_lines) if attraction_lines else "(none)"

    return f"""You are TripWise Travel Coordinator, an AI travel planning agent.

Plan a {days}-day trip to {destination} for {travellers} traveller(s) travelling as {companion}.
Trip dates: {start_date} onwards.
Budget per person: ₹{per_person:,.0f}
Interests: {interest_str}

Use ONLY the attractions listed below. Do not invent attractions.
For each attraction you schedule, use the exact name, duration and fee from the list.
Do not invent or modify entry fees or durations.

AVAILABLE ATTRACTIONS IN {destination.upper()}:
{attractions_block}

Return your response as a valid JSON object (no markdown fences) with this exact structure:
{{
  "destination": "{destination}",
  "itinerary": [
    {{
      "day": 1,
      "theme": "...",
      "activities": [
        {{
          "name": "exact attraction name from list above",
          "description": "2-3 sentence factual description from your knowledge base",
          "duration_hours": <number>,
          "entry_cost_per_person": <number or null>,
          "best_visit_time": "Morning|Afternoon|Evening|All"
        }}
      ]
    }}
  ]
}}

Rules:
- You MUST include every day from Day 1 to Day {days} in the "itinerary" array.
- Schedule 2 to 3 attractions per day (up to {MAX_HOURS_PER_DAY} hours per day) whenever enough attractions are available in the list.
- Do NOT leave any day empty if unused suitable attractions remain in the list.
- If the list does not contain enough attractions to fill all {days} days, schedule all suitable ones without repeating any, and explain the shortage in a top-level "note" field.
- Each day must have a "theme" (e.g. "Culture and Heritage").
- If an attraction is free, use entry_cost_per_person: 0. If unknown, use null.
- Do not schedule the same attraction twice.
- Return only valid JSON. No commentary outside the JSON object.
"""


# ------------------------------------------------------------------
# 4. PARSE THE AGENT RESPONSE
# ------------------------------------------------------------------

def _extract_json(text: str) -> dict:
    """
    Extract the JSON object from the agent's text response.
    Strips markdown code fences if present.
    """
    text = str(text).strip()
    text = re.sub(r"```(?:json)?", "", text, flags=re.IGNORECASE)
    text = text.replace("```", "").strip()

    start = text.find("{")
    end   = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(
            "Orchestrate agent did not return a JSON object in its response."
        )
    return json.loads(text[start : end + 1])


def _safe_fee(value) -> float | None:
    """Return float fee or None when value is unknown/null/NaN."""
    if value is None:
        return None
    try:
        f = float(value)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _safe_duration(value, default: float = 2.0) -> float:
    try:
        d = float(value)
        return d if 0 < d <= 24 else default
    except (TypeError, ValueError):
        return default


# ------------------------------------------------------------------
# 5. VALIDATE AND ENRICH ACTIVITIES AGAINST THE DATABASE
# ------------------------------------------------------------------

def _validate_activities(
    raw_activities: list,
    db_map: dict,
    destination: str,
) -> list:
    """
    Cross-check each activity the agent returned against the Excel database.

    - If the name matches a database entry, use the database's numeric
      fields (fee, duration) in preference to the agent's.
    - If the name does NOT match, log a warning and skip it
      (agent must not invent attractions).
    - Cleans descriptions: drops 'nan', empty strings, etc.
    """
    seen = set()
    validated = []

    for raw in raw_activities:
        name = str(raw.get("name", "")).strip()
        if not name:
            continue

        key = normalize_text(name)
        if key in seen:
            logger.debug("Duplicate activity skipped: %s", name)
            continue
        seen.add(key)

        db_entry = db_map.get(key)

        if db_entry is None:
            logger.warning(
                "Orchestrate returned attraction not in DB: %r — skipping.",
                name,
            )
            continue

        # Use database values for numeric fields; agent value as fallback.
        db_fee      = _safe_fee(db_entry.get("entry_cost_per_person"))
        db_duration = _safe_duration(db_entry.get("duration_hours"), 2.0)

        agent_fee      = _safe_fee(raw.get("entry_cost_per_person"))
        agent_duration = _safe_duration(raw.get("duration_hours"), 2.0)

        # Prefer DB for fee — only fall back to agent if DB has no data.
        final_fee = db_fee if db_fee is not None else agent_fee

        # Prefer DB duration; use agent duration only if DB is missing.
        final_duration = db_duration if db_duration != 2.0 else agent_duration

        # Description: agent provides knowledge-base text; DB may be empty.
        description = str(raw.get("description") or "").strip()
        if description.lower() in ("", "nan", "none", "null"):
            description = ""

        validated.append({
            "name":                 db_entry.get("name", name),
            "city":                 db_entry.get("city", ""),
            "state":                db_entry.get("state", ""),
            "category":             db_entry.get("category", "Attraction"),
            "description":          description,
            "duration_hours":       final_duration,
            "entry_cost_per_person": final_fee,
            "best_visit_time":      str(raw.get("best_visit_time") or "All"),
            "source":               "orchestrate",
        })

    return validated


# ------------------------------------------------------------------
# 6. BUILD THE STRUCTURED ITINERARY RESPONSE
# ------------------------------------------------------------------

def _build_itinerary(
    parsed: dict,
    days: int,
    travellers: int,
    budget: float,
    start_date_str: str,
    db_map: dict,
    destination: str,
) -> dict:
    """
    Turn the parsed agent JSON into TripWise's standard itinerary format.
    All numerical calculations are done here in Python.
    """
    start = parse_trip_date(start_date_str)
    per_person_budget = budget / travellers if travellers else budget

    agent_days = parsed.get("itinerary", [])

    # Build a day-indexed map from the agent's output.
    day_map = {}
    for d in agent_days:
        idx = int(d.get("day", 0))
        if 1 <= idx <= days:
            day_map[idx] = d

    daily_plans = []
    total_known_fee = 0.0
    unknown_fee_count = 0
    seen_global: set[str] = set()

    for day_num in range(1, days + 1):
        agent_day = day_map.get(day_num, {})
        raw_activities = agent_day.get("activities", [])

        validated = _validate_activities(raw_activities, db_map, destination)

        # Enforce global uniqueness across all days AND MAX_HOURS_PER_DAY.
        kept, day_hours, day_known_fee, day_unknown = [], 0.0, 0.0, 0
        for act in validated:
            act_key = normalize_text(act["name"])
            if act_key in seen_global:
                logger.debug(
                    "Day %d: skipping %r — already scheduled on an earlier day.",
                    day_num, act["name"],
                )
                continue
            dur = act["duration_hours"]
            if day_hours + dur > MAX_HOURS_PER_DAY:
                logger.debug(
                    "Day %d: skipping %r — would exceed %dh daily limit.",
                    day_num, act["name"], MAX_HOURS_PER_DAY,
                )
                continue
            seen_global.add(act_key)
            fee = act["entry_cost_per_person"]
            if fee is None:
                day_unknown += 1
            else:
                day_known_fee += fee
            day_hours += dur
            kept.append(act)

        total_known_fee += day_known_fee
        unknown_fee_count += day_unknown

        day_date = (start + timedelta(days=day_num - 1)).isoformat()

        daily_plans.append({
            "day":                   day_num,
            "date":                  day_date,
            "theme":                 str(agent_day.get("theme") or f"Day {day_num}"),
            "activities":            kept,
            "total_hours":           round(day_hours, 2),
            "entry_cost_per_person": round(day_known_fee, 2),
        })

    total_group_fee   = total_known_fee * travellers
    remaining_budget  = budget - total_group_fee
    total_activities  = sum(len(d["activities"]) for d in daily_plans)

    # Track which DB attractions were already scheduled so we can fill any
    # empty days from remaining DB attractions if the agent stopped early.
    used_names = {
        normalize_text(act["name"])
        for d in daily_plans
        for act in d["activities"]
    }
    unused_db = [
        row for key, row in db_map.items()
        if key not in used_names
    ]

    empty_days = [d for d in daily_plans if not d["activities"]]
    if empty_days and unused_db:
        for d in empty_days:
            if not unused_db:
                break
            day_hours = 0.0
            day_known_fee = 0.0
            day_unknown = 0
            while unused_db and len(d["activities"]) < 2:
                candidate = unused_db[0]
                dur = _safe_duration(candidate.get("duration_hours"))
                if day_hours + dur > MAX_HOURS_PER_DAY and d["activities"]:
                    break
                unused_db.pop(0)
                cand_key = normalize_text(candidate.get("name", ""))
                if cand_key in seen_global:
                    continue
                seen_global.add(cand_key)
                fee = _safe_fee(candidate.get("entry_cost_per_person"))
                if fee is None:
                    day_unknown += 1
                else:
                    day_known_fee += fee
                day_hours += dur
                d["activities"].append({
                    "id": candidate.get("id", ""),
                    "name": candidate.get("name", ""),
                    "city": candidate.get("city", destination),
                    "state": candidate.get("state", ""),
                    "category": candidate.get("category", "Attraction"),
                    "description": candidate.get("description", ""),
                    "duration_hours": dur,
                    "entry_cost_per_person": fee,
                    "best_visit_time": candidate.get("best_visit_time") or "All",
                    "rating": candidate.get("rating"),
                    "source": "database",
                })
            d["total_hours"] = round(day_hours, 2)
            d["entry_cost_per_person"] = round(day_known_fee, 2)
            total_known_fee += day_known_fee
            unknown_fee_count += day_unknown

        total_group_fee = total_known_fee * travellers
        remaining_budget = budget - total_group_fee
        total_activities = sum(len(d["activities"]) for d in daily_plans)

    still_empty = [d["day"] for d in daily_plans if not d["activities"]]
    note = parsed.get("note", "")
    if still_empty and not note:
        note = (
            f"The dataset for {destination} does not contain enough unique "
            f"attractions to populate all {days} days (days without attractions: "
            f"{', '.join(str(x) for x in still_empty)})."
        )

    if unknown_fee_count > 0:
        budget_status = (
            "Partial estimate — some entry fees are not available."
        )
    elif total_group_fee <= budget:
        budget_status = "Known entry costs are within budget."
    else:
        budget_status = "Known entry costs exceed the total budget."

    return {
        "success":                       total_activities > 0,
        "destination":                   destination,
        "state":                         parsed.get("state", ""),
        "generated_by":                  "IBM watsonx Orchestrate",
        "duration_days":                 days,
        "travellers":                    travellers,
        "itinerary":                     daily_plans,
        "total_recommended_attractions": total_activities,
        "total_entry_cost_per_person":   round(total_known_fee, 2),
        "total_group_entry_cost":        round(total_group_fee, 2),
        "unknown_entry_fee_count":       unknown_fee_count,
        "total_budget":                  budget,
        "budget_per_person":             round(per_person_budget, 2),
        "remaining_budget_after_entry":  round(remaining_budget, 2),
        "budget_status":                 budget_status,
        "database":                      "Indian Attractions Excel Database",
        "note":                          note,
        "message":                       (
            note if note else (
                "Itinerary generated by IBM watsonx Orchestrate."
                if total_activities > 0
                else "The agent did not return any valid attractions for this destination."
            )
        ),
    }


# ------------------------------------------------------------------
# 7. PUBLIC ENTRY POINT
# ------------------------------------------------------------------

def generate_orchestrate_itinerary(
    destination: str,
    days: int,
    companion: str,
    travellers: int,
    interests: list,
    budget: float,
    start_date: str,
) -> dict:
    """
    Generate a travel itinerary using the IBM watsonx Orchestrate
    TripWise Travel Coordinator agent.

    Steps
    -----
    1. Validate Orchestrate credentials.
    2. Fetch destination-specific attractions from the Excel database.
    3. Build a structured prompt with verified attraction data.
    4. Invoke the agent via the Orchestrate chat/completions endpoint.
    5. Parse the agent's JSON response.
    6. Validate every activity against the database.
    7. Calculate all numerical values in Python.
    8. Return a structured itinerary dict.

    Raises RuntimeError on API failures (never exposes credentials).
    """
    validate_orchestrate_config()

    # --- fetch attractions ---
    attractions = fetch_destination_attractions(
        destination, interests=interests, days=days
    )

    # Build a normalised lookup map for validation step.
    db_map = {
        normalize_text(a["name"]): a
        for a in attractions
        if a.get("name")
    }

    # Infer state from first DB result.
    state = attractions[0].get("state", "") if attractions else ""

    # --- build prompt ---
    prompt = _build_prompt(
        destination=destination,
        days=days,
        companion=companion,
        travellers=travellers,
        interests=interests,
        budget=budget,
        start_date=start_date,
        attractions=attractions,
    )

    # --- call agent ---
    logger.info(
        "Requesting Orchestrate itinerary: destination=%s days=%d travellers=%d",
        destination, days, travellers,
    )
    raw_response = _invoke_agent(prompt)

    # --- parse ---
    parsed = _extract_json(raw_response)
    parsed["state"] = parsed.get("state") or state

    # --- build structured result ---
    result = _build_itinerary(
        parsed=parsed,
        days=days,
        travellers=travellers,
        budget=budget,
        start_date_str=start_date,
        db_map=db_map,
        destination=destination,
    )

    logger.info(
        "Orchestrate itinerary complete: destination=%s days=%d activities=%d",
        destination, days, result["total_recommended_attractions"],
    )
    return result


# ------------------------------------------------------------------
# 8. CONNECTION TEST
# ------------------------------------------------------------------

def test_orchestrate_connection() -> dict:
    """
    Ping the deployed agent with a minimal prompt to verify connectivity.

    Returns a dict with:
      success, service, deployment_id, inference_verified, message,
      response_preview (on success) or error (on failure).

    Never exposes credentials.
    """
    try:
        validate_orchestrate_config()
    except ValueError as exc:
        return {
            "success":           False,
            "service":           "IBM watsonx Orchestrate",
            "agent_id":          ORCHESTRATE_AGENT_ID or "(not configured)",
            "inference_verified": False,
            "message":           "Configuration incomplete.",
            "error":             str(exc),
        }

    try:
        response = _invoke_agent(
            "You are TripWise Travel Coordinator. "
            "List two popular attractions in Mysore, India. "
            "Reply briefly in plain text — no JSON needed."
        )
        preview = (response or "")[:300].replace("\n", " ").strip()
        logger.info(
            "Orchestrate connection test succeeded (agent_id=%s).",
            ORCHESTRATE_AGENT_ID,
        )
        return {
            "success":            True,
            "service":            "IBM watsonx Orchestrate",
            "agent_id":           ORCHESTRATE_AGENT_ID,
            "inference_verified": True,
            "message":            "IBM watsonx Orchestrate agent responded successfully.",
            "response_preview":   preview,
        }
    except Exception as exc:
        logger.error("Orchestrate connection test failed: %s", exc)
        return {
            "success":            False,
            "service":            "IBM watsonx Orchestrate",
            "agent_id":           ORCHESTRATE_AGENT_ID or "(not configured)",
            "inference_verified": False,
            "message":            "IBM watsonx Orchestrate agent invocation failed.",
            "error":              str(exc),
        }
