
import json
import logging
import re
import math

from datetime import date, datetime, timedelta

from ibm_watsonx_ai.foundation_models import ModelInference
from ibm_watsonx_ai.foundation_models.schema import TextChatParameters

from config import (
    IBM_API_KEY,
    IBM_PROJECT_ID,
    IBM_URL,
    GRANITE_MODEL_ID,
    GRANITE_REQUEST_TIMEOUT,
    validate_ibm_config
)

logger = logging.getLogger(__name__)

from database_service import get_attractions


# ==================================================
# CONFIGURATION
# ==================================================

MAX_HOURS_PER_DAY = 8
TARGET_HOURS_PER_DAY = 6
MAX_ATTRACTIONS = 60

# Only known spelling aliases are allowed.
# Never use fuzzy matching to silently switch cities.
# "mysuru" is the official Kannada name; the dataset uses "Mysore".
DESTINATION_ALIASES = {
    "bengaluru": ["Bengaluru", "Bangalore"],
    "bangalore": ["Bangalore", "Bengaluru"],
    "mysuru": ["Mysuru", "Mysore"],
    "mysore": ["Mysore", "Mysuru"],
}


# ==================================================
# 1. BASIC HELPERS
# ==================================================

def normalize_text(value):
    """Normalize text for safe comparisons."""

    if value is None:
        return ""

    return str(value).strip().casefold()


def safe_number(value, default=0):

    try:

        if value is None:
            return default

        number = float(value)

        if not math.isfinite(number):
            return default

        return number

    except (ValueError, TypeError):

        return default


def parse_trip_date(value):

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    if not value:

        raise ValueError(
            "Please select your travel start date."
        )

    try:

        return datetime.strptime(
            str(value),
            "%Y-%m-%d"
        ).date()

    except ValueError:

        raise ValueError(
            "Invalid travel start date. Use YYYY-MM-DD."
        )


def normalize_destination(destination):

    destination = str(destination).strip()

    return DESTINATION_ALIASES.get(
        normalize_text(destination),
        [destination]
    )


# ==================================================
# 2. IBM GRANITE CONNECTION
# ==================================================

def generate_granite_text(prompt, max_new_tokens=1200):
    """
    Call IBM Granite via the watsonx.ai chat API and return the
    generated text string.

    Uses the chat endpoint (/ml/v1/text/chat) which is the current
    IBM-recommended interface.  The older generate_text endpoint
    (/ml/v1/text/generation) is deprecated as of watsonx.ai SDK 1.9.x.

    Raises:
        ValueError: missing or invalid credentials / config.
        RuntimeError: Granite API call failed (network, auth, quota, timeout).
    """

    validate_ibm_config()

    credentials = {
        "url": IBM_URL,
        "apikey": IBM_API_KEY
    }

    model = ModelInference(
        model_id=GRANITE_MODEL_ID,
        credentials=credentials,
        project_id=IBM_PROJECT_ID
    )

    logger.info(
        "Calling IBM Granite (chat) model=%s url=%s",
        GRANITE_MODEL_ID,
        IBM_URL
    )

    params = TextChatParameters(
        temperature=0.3,
        max_tokens=max_new_tokens,
        top_p=0.9,
        time_limit=GRANITE_REQUEST_TIMEOUT * 1000  # SDK expects milliseconds
    )

    messages = [
        {"role": "user", "content": prompt}
    ]

    try:
        response = model.chat(
            messages=messages,
            params=params
        )
    except Exception as exc:
        # Classify the error so callers can log the right severity.
        msg = str(exc)
        if "timeout" in msg.lower() or "timed out" in msg.lower():
            raise RuntimeError(
                f"IBM Granite request timed out after {GRANITE_REQUEST_TIMEOUT}s."
            ) from exc
        if "401" in msg or "403" in msg or "authentication" in msg.lower() or "unauthorized" in msg.lower():
            raise RuntimeError(
                "IBM Granite authentication failed. Check IBM_API_KEY and IBM_PROJECT_ID."
            ) from exc
        if "429" in msg or "quota" in msg.lower() or "rate limit" in msg.lower():
            raise RuntimeError(
                "IBM Granite quota or rate limit exceeded."
            ) from exc
        raise RuntimeError(
            f"IBM Granite API error: {msg}"
        ) from exc

    # Extract the assistant message text from the chat response.
    try:
        text = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            "IBM Granite returned an unexpected response structure."
        ) from exc

    logger.info(
        "IBM Granite responded successfully (model=%s).",
        GRANITE_MODEL_ID
    )

    return text


# ==================================================
# 3. EXTRACT JSON FROM GRANITE
# ==================================================

def extract_json(response):

    text = str(response).strip()

    text = re.sub(
        r"```(?:json)?",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = text.replace("```", "").strip()

    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1:

        raise ValueError(
            "Granite did not return valid JSON."
        )

    return json.loads(text[start:end + 1])


# ==================================================
# 4. INTEREST FILTERING
# ==================================================

def filter_by_interests(places, interests=None):

    if not interests:
        return places

    selected_interests = {
        normalize_text(item)
        for item in interests
    }

    matching_places = []

    for place in places:

        tags = {
            normalize_text(tag)
            for tag in place.get("interests", [])
        }

        if selected_interests.intersection(tags):
            matching_places.append(place)

    # If derived tags do not match, retain the
    # destination's attractions instead of returning
    # an empty list.
    return matching_places if matching_places else places


# ==================================================
# 5. VERIFY DESTINATION SCOPE
# ==================================================

def verify_city_places(places, allowed_cities):

    allowed = {
        normalize_text(city)
        for city in allowed_cities
    }

    verified = []

    for place in places:

        actual_city = normalize_text(
            place.get("city", "")
        )

        if actual_city in allowed:
            verified.append(place)

    return verified


def verify_state_places(places, selected_state):

    selected = normalize_text(selected_state)

    verified = []

    for place in places:

        actual_state = normalize_text(
            place.get("state", "")
        )

        if actual_state == selected:
            verified.append(place)

    return verified


# ==================================================
# 6. FETCH ATTRACTIONS STRICTLY BY DESTINATION
# ==================================================

def fetch_destination_attractions(
    destination,
    interests=None,
    days=1
):

    destination = str(destination).strip()

    if not destination:

        raise ValueError(
            "Please select a destination."
        )

    destination_names = normalize_destination(
        destination
    )

    # ----------------------------------------------
    # FIRST: SEARCH THE EXACT CITY
    # ----------------------------------------------

    city_places = []

    for city_name in destination_names:

        results = get_attractions(
            city=city_name
        )

        city_places.extend(results)

    # Verify that every result actually belongs
    # to the requested city or its known alias.
    city_places = verify_city_places(
        city_places,
        destination_names
    )

    # ----------------------------------------------
    # IF CITY EXISTS, USE CITY ONLY
    # ----------------------------------------------

    if city_places:

        all_places = city_places

        destination_type = "city"

    else:

        # ------------------------------------------
        # OTHERWISE, SEARCH THE EXACT STATE
        # ------------------------------------------

        state_places = get_attractions(
            state=destination
        )

        # Verify the state returned by the database.
        state_places = verify_state_places(
            state_places,
            destination
        )

        if not state_places:

            raise ValueError(
                f"No attractions found for '{destination}'. "
                "Please check the destination spelling "
                "or select a city/state from the dropdown."
            )

        all_places = state_places

        destination_type = "state"

    # ----------------------------------------------
    # REMOVE DUPLICATES
    # ----------------------------------------------

    unique_places = {}

    for place in all_places:

        name = str(
            place.get("name", "")
        ).strip()

        if not name:
            continue

        key = normalize_text(name)

        if key not in unique_places:
            unique_places[key] = place

    all_places = list(
        unique_places.values()
    )

    if not all_places:

        raise ValueError(
            f"No valid attractions found for {destination}."
        )

    # ----------------------------------------------
    # FILTER INTERESTS
    # ----------------------------------------------

    all_places = filter_by_interests(
        all_places,
        interests
    )

    # ----------------------------------------------
    # VERIFY SCOPE AGAIN AFTER FILTERING
    # ----------------------------------------------

    if destination_type == "city":

        all_places = verify_city_places(
            all_places,
            destination_names
        )

    else:

        all_places = verify_state_places(
            all_places,
            destination
        )

    if not all_places:

        raise ValueError(
            f"No attractions available within {destination}."
        )

    # ----------------------------------------------
    # SORT BY RATING
    # ----------------------------------------------

    all_places.sort(
        key=lambda place: safe_number(
            place.get("rating"),
            0
        ),
        reverse=True
    )

    # ----------------------------------------------
    # LIMIT CATALOG SIZE
    # ----------------------------------------------

    all_places = all_places[:MAX_ATTRACTIONS]

    logger.debug(
        "Destination filter: destination=%s type=%s attractions=%d",
        destination,
        destination_type,
        len(all_places)
    )

    return all_places


# ==================================================
# 7. DATE AVAILABILITY
# ==================================================

def is_place_available_on_date(place, visit_date):

    weekly_off = str(
        place.get("weekly_off_day", "")
    ).strip()

    unknown_values = [
        "",
        "nan",
        "none",
        "not provided",
        "not provided in source"
    ]

    # Missing weekly-off data does not mean closed.
    # Availability cannot be guaranteed in this case.
    if normalize_text(weekly_off) in unknown_values:
        return True

    weekday = visit_date.strftime("%A")

    return normalize_text(weekly_off) != normalize_text(weekday)


# ==================================================
# 8. BUILD DATE-WISE ATTRACTION DATABASE
# ==================================================

def build_date_wise_attractions(
    destination,
    days,
    interests,
    start_date
):

    all_places = fetch_destination_attractions(
        destination=destination,
        interests=interests,
        days=days
    )

    daily_attractions = {}

    all_unique_places = {}

    for place in all_places:

        key = normalize_text(
            place.get("name", "")
        )

        if not key:
            continue

        all_unique_places[key] = {
            "place": place,
            "available_on": []
        }

    # ----------------------------------------------
    # CHECK EACH TRAVEL DATE
    # ----------------------------------------------

    for day_number in range(1, days + 1):

        current_date = start_date + timedelta(
            days=day_number - 1
        )

        available_places = []

        for place in all_places:

            if is_place_available_on_date(
                place,
                current_date
            ):

                available_places.append(place)

                key = normalize_text(
                    place.get("name", "")
                )

                all_unique_places[key][
                    "available_on"
                ].append(
                    current_date.isoformat()
                )

        daily_attractions[day_number] = available_places

    if not all_unique_places:

        raise ValueError(
            "No attractions are available for the selected dates."
        )

    return daily_attractions, all_unique_places


# ==================================================
# 9. PREPARE GRANITE CATALOG
# ==================================================

def prepare_catalog(all_unique_places):

    catalog = []

    for item in all_unique_places.values():

        place = item["place"]

        fee_value = place.get(
            "entry_cost_per_person"
        )

        fee = safe_number(
            fee_value,
            None
        )

        duration = safe_number(
            place.get("duration_hours"),
            2
        )

        if duration <= 0:
            duration = 2

        catalog.append({

            "name": place.get("name", ""),

            "city": place.get("city", ""),

            "state": place.get("state", ""),

            "category": place.get(
                "category",
                "Attraction"
            ),

            "description": (
                place.get("description")
                or "Description not available."
            ),

            "duration_hours": duration,

            "entry_cost_per_person": fee,

            "rating": safe_number(
                place.get("rating"),
                0
            ),

            "best_visit_time": place.get(
                "best_visit_time",
                "All"
            ),

            "interests": place.get(
                "interests",
                []
            ),

            "available_on": item["available_on"],

            "weekly_off_day": place.get(
                "weekly_off_day",
                ""
            )

        })

    return catalog


# ==================================================
# 10. CREATE ACTIVITY OBJECT
# ==================================================

def create_activity(place):

    duration = safe_number(
        place.get("duration_hours"),
        2
    )

    if duration <= 0:
        duration = 2

    fee = safe_number(
        place.get("entry_cost_per_person"),
        None
    )

    return {

        "name": place.get("name", ""),

        "category": place.get(
            "category",
            "Attraction"
        ),

        "description": (
            place.get("description")
            or "Description not available."
        ),

        "duration_hours": duration,

        "entry_cost_per_person": fee,

        "best_visit_time": place.get(
            "best_visit_time",
            "All"
        ),

        "weekly_off_day": place.get(
            "weekly_off_day",
            ""
        )

    }


# ==================================================
# 11. ADD ACTIVITY TO A DAY
# ==================================================

def add_activity_to_day(day_plan, place, used_places):

    key = normalize_text(
        place.get("name", "")
    )

    if not key or key in used_places:
        return False

    activity = create_activity(place)

    duration = activity["duration_hours"]

    if (
        day_plan["total_hours"] + duration
        > MAX_HOURS_PER_DAY
    ):
        return False

    day_plan["activities"].append(activity)

    day_plan["total_hours"] += duration

    fee = activity["entry_cost_per_person"]

    if fee is None:

        day_plan["unknown_entry_fee_count"] += 1

    else:

        day_plan["entry_cost_per_person"] += fee

    used_places.add(key)

    return True


# ==================================================
# 12. GENERATE PERSONALIZED ITINERARY
# ==================================================

def generate_granite_itinerary(
    destination,
    days,
    companion,
    travellers,
    interests,
    budget,
    start_date=None
):

    # ----------------------------------------------
    # VALIDATE INPUTS
    # ----------------------------------------------

    if not isinstance(days, int) or not 1 <= days <= 30:

        raise ValueError(
            "Trip duration must be between 1 and 30 days."
        )

    if not isinstance(travellers, int) or travellers < 1:

        raise ValueError(
            "At least one traveller is required."
        )

    budget = safe_number(budget, -1)

    if budget < 0:

        raise ValueError(
            "Budget cannot be negative."
        )

    if companion not in [
        "Friends",
        "Family",
        "Couple",
        "Solo"
    ]:

        raise ValueError(
            "Invalid travel companion."
        )

    if not isinstance(interests, list):

        raise ValueError(
            "Interests must be a list."
        )

    if not destination or not str(destination).strip():

        raise ValueError(
            "Please select a destination."
        )

    destination = str(destination).strip()

    # ----------------------------------------------
    # VALIDATE DATES
    # ----------------------------------------------

    start_date = parse_trip_date(start_date)

    if start_date < date.today():

        raise ValueError(
            "Travel date cannot be in the past."
        )

    end_date = start_date + timedelta(
        days=days - 1
    )

    # ----------------------------------------------
    # LOAD ONLY SELECTED DESTINATION ATTRACTIONS
    # ----------------------------------------------

    daily_attractions, all_unique_places = (
        build_date_wise_attractions(
            destination=destination,
            days=days,
            interests=interests,
            start_date=start_date
        )
    )

    catalog = prepare_catalog(
        all_unique_places
    )

    per_person_budget = budget / travellers

    # ----------------------------------------------
    # PREPARE DATE-WISE AVAILABILITY
    # ----------------------------------------------

    date_wise_options = []

    for day_number in range(1, days + 1):

        current_date = start_date + timedelta(
            days=day_number - 1
        )

        available_names = [
            place["name"]
            for place in daily_attractions[day_number]
        ]

        date_wise_options.append({

            "day": day_number,

            "date": current_date.isoformat(),

            "available_attractions": available_names

        })

    # ----------------------------------------------
    # GRANITE PROMPT
    # ----------------------------------------------

    prompt = f"""
You are TripWise AI, a travel planning assistant.

Create a personalized {days}-day itinerary.

DESTINATION: {destination}

START DATE: {start_date.isoformat()}

END DATE: {end_date.isoformat()}

TRAVELLERS: {travellers}

COMPANION: {companion}

INTERESTS: {json.dumps(interests)}

TOTAL GROUP BUDGET: INR {budget}

BUDGET PER PERSON: INR {per_person_budget}

MAXIMUM DAILY SCHEDULED HOURS: {MAX_HOURS_PER_DAY}

IMPORTANT DESTINATION RULE:

Every attraction in the database belongs to the selected
destination scope.

Do not add any attraction outside the provided database.

Do not recommend attractions from another city or state.

ATTRACTION DATABASE:

{json.dumps(catalog, ensure_ascii=False)}

DATE-WISE AVAILABILITY:

{json.dumps(date_wise_options, ensure_ascii=False)}

STRICT RULES:

1. Use only exact attraction names from the database.
2. Never invent attractions.
3. Never invent entrance fees.
4. Do not repeat attractions.
5. Follow date-wise availability.
6. Never schedule a known weekly closing day.
7. Maximum 8 scheduled hours per day.
8. Try to distribute attractions across all days.
9. Do not leave a day empty when suitable places remain.
10. Prioritize user interests.
11. Consider the travel companion.
12. Prefer highly rated attractions.
13. Consider best visit time.
14. Do not invent opening hours or travel times.
15. Return all days in chronological order.

Return ONLY valid JSON:

{{
    "days": [
        {{
            "day": 1,
            "places": [
                "Exact Attraction Name"
            ]
        }}
    ]
}}
"""

    # ----------------------------------------------
    # CALL GRANITE
    # ----------------------------------------------

    response = generate_granite_text(
        prompt,
        max_new_tokens=1200
    )

    ai_plan = extract_json(response)

    if not isinstance(ai_plan, dict):

        raise ValueError(
            "Invalid Granite response."
        )

    if not isinstance(ai_plan.get("days"), list):

        raise ValueError(
            "Granite did not return a valid daily itinerary."
        )

    # ----------------------------------------------
    # PREPARE DAILY PLANS
    # ----------------------------------------------

    daily_plans = []

    for day_number in range(1, days + 1):

        current_date = start_date + timedelta(
            days=day_number - 1
        )

        daily_plans.append({

            "day": day_number,

            "date": current_date.isoformat(),

            "activities": [],

            "total_hours": 0,

            "entry_cost_per_person": 0,

            "unknown_entry_fee_count": 0

        })

    place_lookup = {
        key: item["place"]
        for key, item in all_unique_places.items()
    }

    used_places = set()

    # ----------------------------------------------
    # VALIDATE GRANITE RECOMMENDATIONS
    # ----------------------------------------------

    for ai_day in ai_plan["days"]:

        if not isinstance(ai_day, dict):
            continue

        try:

            day_number = int(
                ai_day.get("day", 0)
            )

        except (ValueError, TypeError):

            continue

        if not 1 <= day_number <= days:
            continue

        if not isinstance(ai_day.get("places"), list):
            continue

        selected_day = daily_plans[
            day_number - 1
        ]

        allowed_places = {
            normalize_text(place.get("name"))
            for place in daily_attractions[day_number]
        }

        for place_name in ai_day["places"]:

            if not isinstance(place_name, str):
                continue

            key = normalize_text(place_name)

            if key not in place_lookup:
                continue

            if key not in allowed_places:
                continue

            add_activity_to_day(
                selected_day,
                place_lookup[key],
                used_places
            )

    # ----------------------------------------------
    # FILL REMAINING DAILY TIME
    # ----------------------------------------------

    # Unlike the earlier version, this fills days
    # that have one activity as well as completely
    # empty days. It only uses attractions from the
    # selected city or selected state.

    for day_number in range(1, days + 1):

        selected_day = daily_plans[
            day_number - 1
        ]

        available_places = daily_attractions[
            day_number
        ]

        for place in available_places:

            if (
                selected_day["total_hours"]
                >= TARGET_HOURS_PER_DAY
            ):
                break

            add_activity_to_day(
                selected_day,
                place,
                used_places
            )

    # ----------------------------------------------
    # CHECK RESULT
    # ----------------------------------------------

    total_selected = sum(
        len(day["activities"])
        for day in daily_plans
    )

    if total_selected == 0:

        raise ValueError(
            f"No suitable attractions were found "
            f"within {destination} for the selected dates."
        )

    # ----------------------------------------------
    # BUDGET CALCULATIONS
    # ----------------------------------------------

    total_entry_per_person = sum(
        day["entry_cost_per_person"]
        for day in daily_plans
    )

    total_group_entry_cost = (
        total_entry_per_person * travellers
    )

    unknown_fee_count = sum(
        day["unknown_entry_fee_count"]
        for day in daily_plans
    )

    remaining_budget = (
        budget - total_group_entry_cost
    )

    if unknown_fee_count > 0:

        budget_status = (
            "Partial estimate: some attraction entrance "
            "fees are not available in the database."
        )

    elif total_group_entry_cost <= budget:

        budget_status = (
            "Known attraction entry costs are within budget."
        )

    else:

        budget_status = (
            "Known attraction entry costs exceed budget."
        )

    # ----------------------------------------------
    # DESTINATION INFORMATION
    # ----------------------------------------------

    first_place = next(
        iter(all_unique_places.values())
    )["place"]

    state = first_place.get("state", "")

    city_names = sorted({
        str(item["place"].get("city", "")).strip()
        for item in all_unique_places.values()
        if item["place"].get("city")
    })

    destination_scope = (
        "Selected city"
        if len(city_names) == 1
        else "Selected state"
    )

    # ----------------------------------------------
    # FINAL RESPONSE
    # ----------------------------------------------

    return {

        "success": True,

        "destination": destination,

        "state": state,

        "destination_scope": destination_scope,

        "cities_in_catalog": city_names,

        "companion": companion,

        "travellers": travellers,

        "duration_days": days,

        "start_date": start_date.isoformat(),

        "end_date": end_date.isoformat(),

        "interests": interests,

        "daily_hours_limit": MAX_HOURS_PER_DAY,

        "itinerary": daily_plans,

        "total_entry_cost_per_person": round(
            total_entry_per_person,
            2
        ),

        "total_group_entry_cost": round(
            total_group_entry_cost,
            2
        ),

        "total_budget": budget,

        "budget_per_person": round(
            per_person_budget,
            2
        ),

        "remaining_budget_after_entry": round(
            remaining_budget,
            2
        ),

        "unknown_entry_fee_count": unknown_fee_count,

        "budget_status": budget_status,

        "database": "Indian Attractions Excel Database",

        "database_attractions_available": len(
            all_unique_places
        ),

        "total_recommended_attractions": total_selected,

        "generated_by": "IBM Granite"

    }


# ==================================================
# 13. GRANITE CONNECTION TEST
# ==================================================

def test_granite_connection():
    """
    Ping IBM Granite with a minimal prompt to verify real inference.

    Returns a dict suitable for the /api/test-granite endpoint:
      - success         bool   True only after a real model response.
      - service         str    "IBM watsonx.ai"
      - model           str    Configured model ID (never the API key).
      - inference_verified bool Same value as success.
      - message         str    Human-readable outcome.
      - response_preview str   First 300 chars of Granite output (success only).
      - error           str    Sanitised error description (failure only).

    Never exposes IBM_API_KEY or IBM_PROJECT_ID.
    """

    try:

        response = generate_granite_text(
            (
                "You are TripWise AI.\n\n"
                "Recommend three attractions in Mysuru.\n\n"
                "Return a short response."
            ),
            max_new_tokens=200
        )

        logger.info("Granite connection test succeeded (model=%s).", GRANITE_MODEL_ID)

        preview = (response or "")[:300].replace("\n", " ").strip()

        return {

            "success": True,

            "service": "IBM watsonx.ai",

            "model": GRANITE_MODEL_ID,

            "inference_verified": True,

            "message": "IBM Granite responded successfully.",

            "response_preview": preview

        }

    except Exception as error:

        logger.error("Granite connection test failed: %s", error)

        return {

            "success": False,

            "service": "IBM watsonx.ai",

            "model": GRANITE_MODEL_ID,

            "inference_verified": False,

            "message": "IBM Granite inference failed.",

            "error": str(error)

        }


# ==================================================
# 14. DESTINATION ISOLATION TEST
# ==================================================

if __name__ == "__main__":

    print("\nTRIPWISE DESTINATION ISOLATION TEST")

    test_destinations = [
        "Puttaparthi",
        "Visakhapatnam",
        "Bengaluru",
        "Mysuru"
    ]

    for destination in test_destinations:

        print("\n" + "=" * 55)

        print("TEST DESTINATION:", destination)

        try:

            attractions = fetch_destination_attractions(
                destination=destination,
                interests=[],
                days=3
            )

            print(
                "Total attractions:",
                len(attractions)
            )

            for place in attractions:

                print(
                    place["name"],
                    "|",
                    place["city"],
                    "|",
                    place["state"]
                )

            # Additional safety check.
            if normalize_text(destination) == "puttaparthi":

                incorrect_places = [
                    place
                    for place in attractions
                    if normalize_text(
                        place.get("city")
                    ) != "puttaparthi"
                ]

                if incorrect_places:

                    print(
                        "ERROR: Wrong-city attractions detected!"
                    )

                else:

                    print(
                        "PASS: Puttaparthi contains only "
                        "Puttaparthi attractions."
                    )

        except Exception as error:

            print(
                "TEST ERROR:",
                str(error)
            )

    print("\nDESTINATION TEST COMPLETED.")
