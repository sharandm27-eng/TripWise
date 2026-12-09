
import math
import logging

from database_service import get_attractions

logger = logging.getLogger(__name__)

MAX_HOURS_PER_DAY = 8

# Companion values that the Excel DB may contain.
# The master dataset marks companion_suitability as "Not provided in source"
# for most records; treat that as suitable for all companion types.
_UNKNOWN_COMPANIONS = {
    "", "nan", "none", "not provided", "not provided in source"
}


def _safe_fee(value):
    """
    Return a numeric entrance fee, or None when the value is genuinely unknown.
    0 means confirmed free; None means data not available.
    """
    if value is None:
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def _safe_description(value):
    """Return a usable description string, or empty string when absent."""
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() in ("nan", "none", "null", ""):
        return ""
    return text


def _duration(place):
    """Return visit duration in hours, defaulting to 2 if missing."""
    try:
        d = float(place.get("duration_hours") or 2)
        return d if d > 0 else 2
    except (TypeError, ValueError):
        return 2


def _companion_match(place, companion):
    """
    Return True when the place is suitable for this companion type.
    If companion_suitability is unknown/missing, treat as suitable for all.
    """
    raw = str(place.get("companions", "")).strip()
    if raw.lower() in _UNKNOWN_COMPANIONS:
        return True  # unknown = do not exclude
    return companion in raw or "All" in raw


def _fetch_places(destination):
    """
    Look up attractions from the master Excel dataset.
    Tries city first, then state.  Returns (places_list, state_string).
    """
    destination = str(destination).strip()

    # City-first lookup (mirrors granite_service destination resolution).
    places = get_attractions(city=destination)
    if places:
        state = places[0].get("state", "")
        return places, state

    # State-level lookup.
    places = get_attractions(state=destination)
    if places:
        state = destination
        return places, state

    return [], ""


def generate_itinerary(
    destination,
    days,
    companion,
    travellers,
    interests,
    budget
):
    # ------------------------------------------------------------------
    # Input validation — identical error responses to the old service.
    # ------------------------------------------------------------------

    if not 1 <= days <= 30:
        return {
            "success": False,
            "message": "Trip duration must be between 1 and 30 days."
        }

    if travellers < 1:
        return {
            "success": False,
            "message": "At least one traveller is required."
        }

    if companion not in ["Friends", "Family", "Couple", "Solo"]:
        return {
            "success": False,
            "message": "Invalid travel companion selection."
        }

    if budget < 0:
        return {
            "success": False,
            "message": "Budget cannot be negative."
        }

    # ------------------------------------------------------------------
    # Load attractions from the master Excel dataset.
    # ------------------------------------------------------------------

    all_places, state = _fetch_places(destination)

    if not all_places:
        return {
            "success": False,
            "message": "Destination not available."
        }

    logger.debug(
        "Fallback: destination=%s state=%s places=%d",
        destination, state, len(all_places)
    )

    # ------------------------------------------------------------------
    # Interest filtering.
    # Interests come from derived_interest_tags (already a list).
    # If no interests are selected, skip filtering.
    # ------------------------------------------------------------------

    if interests:
        selected = {i.lower() for i in interests}
        interest_filtered = [
            p for p in all_places
            if any(tag.lower() in selected for tag in p.get("interests", []))
        ]
        # Keep full list when no tags matched rather than returning empty.
        places = interest_filtered if interest_filtered else all_places
    else:
        places = all_places

    # ------------------------------------------------------------------
    # Companion filtering.
    # companion_suitability is "Not provided in source" for most records;
    # _companion_match() treats unknown values as suitable for all types.
    # ------------------------------------------------------------------

    companion_filtered = [p for p in places if _companion_match(p, companion)]

    # Degrade gracefully when nothing passes the companion filter.
    places = companion_filtered if companion_filtered else places

    # ------------------------------------------------------------------
    # Budget filtering.
    # Remove attractions whose confirmed entrance fee already exceeds
    # the per-person budget share.  Never treat None (unknown) as free.
    # ------------------------------------------------------------------

    per_person_budget = budget / travellers if travellers else budget

    budget_filtered = [
        p for p in places
        if _safe_fee(p.get("entry_cost_per_person")) is None
        or _safe_fee(p.get("entry_cost_per_person")) <= per_person_budget
    ]
    places = budget_filtered if budget_filtered else places

    if not places:
        return {
            "success": False,
            "message": "No matching attractions found. Try other interests."
        }

    # ------------------------------------------------------------------
    # Sort: shorter attractions first for flexible day-filling.
    # ------------------------------------------------------------------

    places.sort(key=lambda p: _duration(p))

    # ------------------------------------------------------------------
    # Multi-day scheduling — balance across days.
    # ------------------------------------------------------------------

    daily_plans = [
        {
            "day": day,
            "activities": [],
            "total_hours": 0.0,
            "entry_cost_per_person": 0.0,
            "unknown_entry_fee_count": 0
        }
        for day in range(1, days + 1)
    ]

    used = set()

    for place in places:
        name_key = place.get("name", "").strip().lower()
        if not name_key or name_key in used:
            continue

        duration = _duration(place)
        fee = _safe_fee(place.get("entry_cost_per_person"))

        # Pick the least-scheduled day that still fits this attraction.
        available_days = [
            d for d in daily_plans
            if d["total_hours"] + duration <= MAX_HOURS_PER_DAY
        ]

        if not available_days:
            continue

        selected_day = min(available_days, key=lambda d: d["total_hours"])

        activity = {
            "name": place.get("name", ""),
            "category": place.get("category", "Attraction"),
            "description": _safe_description(place.get("description")),
            "duration_hours": duration,
            "entry_cost_per_person": fee,
            "best_visit_time": place.get("best_visit_time", "All"),
            "weekly_off_day": place.get("weekly_off_day", ""),
        }

        selected_day["activities"].append(activity)
        selected_day["total_hours"] += duration
        used.add(name_key)

        if fee is None:
            selected_day["unknown_entry_fee_count"] += 1
        else:
            selected_day["entry_cost_per_person"] += fee

    # ------------------------------------------------------------------
    # Cost aggregation.
    # None fees are excluded from the confirmed total; a warning is added
    # when any fees are unknown so the user is not misled.
    # ------------------------------------------------------------------

    total_entry_per_person = sum(
        d["entry_cost_per_person"] for d in daily_plans
    )
    total_group_entry_cost = total_entry_per_person * travellers

    unknown_fee_count = sum(
        d["unknown_entry_fee_count"] for d in daily_plans
    )

    if unknown_fee_count > 0:
        budget_status = (
            "Partial estimate: some attraction entrance "
            "fees are not available in the database."
        )
    elif total_group_entry_cost <= budget:
        budget_status = "Known attraction entry costs are within budget."
    else:
        budget_status = "Known attraction entry costs exceed budget."

    remaining_budget = budget - total_group_entry_cost

    # Remove empty days from the response.
    filled_plans = [d for d in daily_plans if d["activities"]]

    total_activities = sum(len(d["activities"]) for d in filled_plans)

    if total_activities == 0:
        return {
            "success": False,
            "message": "No matching attractions found. Try other interests."
        }

    return {
        "success": True,
        "destination": destination,
        "state": state,
        "companion": companion,
        "travellers": travellers,
        "duration_days": days,
        "interests": interests,
        "daily_hours_limit": MAX_HOURS_PER_DAY,
        "itinerary": filled_plans,
        "total_entry_cost_per_person": round(total_entry_per_person, 2),
        "total_group_entry_cost": round(total_group_entry_cost, 2),
        "unknown_entry_fee_count": unknown_fee_count,
        "total_budget": budget,
        "budget_per_person": round(per_person_budget, 2),
        "remaining_budget_after_entry": round(remaining_budget, 2),
        "budget_status": budget_status,
        "database": "Indian Attractions Excel Database",
        "generated_by": "Rule-Based Fallback Engine"
    }
